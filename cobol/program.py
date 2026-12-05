#!/usr/bin/env python3
"""Reimplementation of cobol/src/program.cbl (GnuCOBOL 3, ORGANIZATION SEQUENTIAL).

Run from the cobol/ directory, the same way as the compiled COBOL program.
Reads src/INPUT.DAT and updates data/ACCOUNTS.DAT, data/BOOKS.DAT and
data/TRANSACTIONS.DAT in place.
"""

import errno
import os
import stat
import sys

ACC_LEN = 34
BOOK_LEN = 28
TXN_LEN = 22
IN_LEN = 22

STATUS_TEXT = {
    10: "end of file",
    30: "permanent file error",
    31: "inconsistent file name",
    35: "file does not exist",
    37: "permission denied",
    41: "file already open",
    42: "file not open",
    43: "READ must be executed first",
    44: "record overflow",
    46: "READ after unsuccessful READ/START",
    47: "READ/START not allowed, file not open for input",
    48: "WRITE not allowed, file not open for output",
    49: "DELETE/REWRITE not allowed, file not open for I-O",
    51: "record locked by another file connector",
    61: "file sharing conflict",
}


class CobolFileError(Exception):
    def __init__(self, status, connector):
        self.status = status
        self.connector = connector


# Files are cached on the first OPEN attempt, newest first, matching libcob.
_FILE_CACHE = []


class SeqFile:
    """Fixed-length record-sequential file, GnuCOBOL built-in handler semantics."""

    def __init__(self, select_name, assign, rec_len):
        self.select_name = select_name
        self.assign = assign
        self.rec_len = rec_len
        self.buf = bytearray(rec_len)
        self.data = bytearray()
        self.pos = 0
        self.read_done = False
        self.open_mode = None
        self.modified = False
        self.unreadable = False
        self._cached = False

    def resolved_name(self):
        """Name used in libcob error text (filename-mapping scratch quirk)."""
        if "/" in self.assign or "\\" in self.assign:
            head = self.assign.replace("\\", "/").split("/", 1)[0]
            return f"{self.select_name} ('{head}' => {self.assign})"
        return f"{self.select_name} ('{self.assign}')"

    def plain_name(self):
        return f"{self.select_name} ('{self.assign}')"

    def _cache(self):
        if not self._cached:
            _FILE_CACHE.insert(0, self)
            self._cached = True

    def open(self, mode):
        self._cache()
        self.read_done = False
        self.pos = 0
        self.modified = False
        self.unreadable = False
        path = self.assign
        if not os.path.lexists(path):
            raise CobolFileError(35, self)
        # INPUT can open a directory; the following READ then fails.
        # I-O and EXTEND need a writable file and reject directories.
        flags = os.O_RDONLY if mode == "input" else os.O_RDWR
        try:
            fd = os.open(path, flags)
        except OSError as err:
            raise CobolFileError(_errno_status(err.errno), self) from err
        try:
            st = os.fstat(fd)
            if stat.S_ISDIR(st.st_mode):
                self.data = bytearray()
                self.unreadable = True
            else:
                chunks = []
                while True:
                    block = os.read(fd, 1024 * 1024)
                    if not block:
                        break
                    chunks.append(block)
                self.data = bytearray(b"".join(chunks))
        except OSError as err:
            os.close(fd)
            raise CobolFileError(_errno_status(err.errno), self) from err
        os.close(fd)
        self.open_mode = mode

    def close(self):
        if self.open_mode in ("io", "extend") and self.modified:
            self._flush()
        self.open_mode = None
        self.read_done = False

    def _flush(self):
        with open(self.assign, "wb") as fh:
            fh.write(self.data)
        self.modified = False

    def read_next(self):
        """Return True when a record (possibly short) is in the buffer.

        A short trailing record is status 04: no I/O exception, but REWRITE
        is rejected because the read is not marked successful. Bytes past the
        short read stay as whatever the record buffer already held.
        """
        self.read_done = False
        if self.unreadable:
            raise CobolFileError(30, self)
        if self.pos >= len(self.data):
            return False
        n = min(self.rec_len, len(self.data) - self.pos)
        self.buf[:n] = self.data[self.pos:self.pos + n]
        self.pos += n
        if n == self.rec_len:
            self.read_done = True
        return True

    def rewrite(self):
        if not self.read_done:
            raise CobolFileError(43, self)
        start = self.pos - self.rec_len
        self.data[start:start + self.rec_len] = self.buf
        self.read_done = False
        self.modified = True

    def write_record(self):
        self.data += self.buf
        self.read_done = False
        self.modified = True


def _errno_status(err):
    if err in (errno.ENOENT,):
        return 35
    if err in (errno.EACCES, errno.EISDIR, errno.EROFS, errno.EPERM):
        return 37
    return 30


def implicit_closes():
    """Warn for connectors still open and persist I-O updates, cache order."""
    for f in _FILE_CACHE:
        if f.open_mode is not None:
            sys.stderr.write(
                f"libcob: warning: implicit CLOSE of {f.plain_name()}\n"
            )
            if f.open_mode in ("io", "extend") and f.modified:
                f._flush()
            f.open_mode = None


def fatal_file_error(err):
    text = STATUS_TEXT.get(err.status, "unknown file error")
    sys.stderr.write(
        f"libcob: error: {text} (status = {err.status:02d}) "
        f"for file {err.connector.resolved_name()}\n"
    )
    implicit_closes()
    sys.stdout.flush()
    sys.stderr.flush()
    raise SystemExit(1)


def stop_run(code=0):
    implicit_closes()
    sys.stdout.flush()
    sys.stderr.flush()
    raise SystemExit(code)


def display(text):
    sys.stdout.write(text + "\n")


def store_common_region(src, src_scale, dst_len, dst_scale):
    """GnuCOBOL store_common_region: decimal-aligned display move.

    Space and NUL become '0'. Every other byte is copied unchanged.
    """
    dst = bytearray(b"0" * dst_len)
    lf1 = -src_scale
    lf2 = -dst_scale
    hf1 = len(src) + lf1
    hf2 = dst_len + lf2
    lcf = lf1 if lf1 > lf2 else lf2
    gcf = hf1 if hf1 < hf2 else hf2
    if gcf > lcf:
        csize = gcf - lcf
        p = hf1 - gcf
        q = hf2 - gcf
        for i in range(csize):
            b = src[p + i]
            dst[q + i] = 0x30 if b in (0x20, 0x00) else b
    return dst


def display_decimal(data, scale):
    """Value of an unsigned USAGE DISPLAY numeric as (mantissa, scale).

    Matches GnuCOBOL 3.1 cob_decimal_set_display for fields up to 19 digits:
    a leading 0xFF is +10**length, a leading NUL is -10**length, other bytes
    are accumulated as (byte - ord('0')) after skipping leading low-nibbles
    of zero, and a negative total is taken as an unsigned 64-bit magnitude.
    """
    if not data:
        return 0, scale
    if data[0] == 0xFF:
        return 10 ** len(data), scale
    if data[0] == 0x00:
        return -(10 ** len(data)), scale
    i = 0
    remaining = len(data)
    while remaining > 1 and (data[i] & 0x0F) == 0:
        i += 1
        remaining -= 1
    n = 0
    for b in data[i:]:
        n = n * 10 + (b - 0x30)
    n &= (1 << 64) - 1
    return n, scale


def _trunc_div(n, d):
    if n < 0:
        return -((-n) // d)
    return n // d


def _rescale(mantissa, scale, target):
    if scale < target:
        return mantissa * 10 ** (target - scale)
    if scale > target:
        return _trunc_div(mantissa, 10 ** (scale - target))
    return mantissa


def format_pic9(value, width):
    """Store an integer into an unsigned PIC 9 field (absolute, low digits)."""
    if value < 0:
        value = -value
    text = str(value)
    if len(text) > width:
        text = text[-width:]
    else:
        text = text.zfill(width)
    return text.encode("ascii")


def apply_amount(record, start, amount, op):
    """ADD/SUBTRACT WS-AMOUNT (scale 2) to/from a PIC 9(10) balance in record."""
    balance = memoryview(record)[start:start + 10]
    bm, bs = display_decimal(bytes(balance), 0)
    am, ascale = display_decimal(bytes(amount), 2)
    target = bs if bs > ascale else ascale
    bm = _rescale(bm, bs, target)
    am = _rescale(am, ascale, target)
    result = (bm - am) if op == "sub" else (bm + am)
    result = _rescale(result, target, 0)
    balance[:] = format_pic9(result, 10)


def cobol_root():
    """Directory of data/ and src/.

    GnuCOBOL resolves the ASSIGN names from the working directory. If this
    script is started somewhere that has no data/ and src/, use the folder
    that contains the script.
    """
    cwd = os.getcwd()
    if os.path.isdir(os.path.join(cwd, "data")) and os.path.isdir(
        os.path.join(cwd, "src")
    ):
        return cwd
    return os.path.dirname(os.path.abspath(__file__))


def run():
    os.chdir(cobol_root())
    accounts = SeqFile("ACCOUNTS-FILE", "data/ACCOUNTS.DAT", ACC_LEN)
    books = SeqFile("BOOKS-FILE", "data/BOOKS.DAT", BOOK_LEN)
    transactions = SeqFile("TRANSACTIONS-FILE", "data/TRANSACTIONS.DAT", TXN_LEN)
    infile = SeqFile("INPUT-FILE", "src/INPUT.DAT", IN_LEN)

    try:
        infile.open("input")
        if not infile.read_next():
            display("Error: Input file is empty")
            stop_run(0)
        buyer_id = bytes(infile.buf[0:4])
        seller_id = bytes(infile.buf[4:8])
        book_id = bytes(infile.buf[8:12])
        # PIC 9(10) -> PIC 9(10)V99, decimal point aligned, fraction zero.
        ws_amount = store_common_region(bytes(infile.buf[12:22]), 0, 12, 2)
        infile.close()

        buyer_found = False
        seller_found = False
        book_found = False
        valid_owner = False

        accounts.open("input")
        while accounts.read_next():
            if bytes(accounts.buf[0:4]) == buyer_id:
                buyer_found = True
            if bytes(accounts.buf[0:4]) == seller_id:
                seller_found = True
        accounts.close()

        books.open("input")
        while books.read_next():
            if bytes(books.buf[0:4]) == book_id:
                book_found = True
                if bytes(books.buf[24:28]) == seller_id:
                    valid_owner = True
        books.close()

        display(" ")

        if not (buyer_found and seller_found and book_found and valid_owner):
            display("Transaction failed due to validation errors")
            stop_run(0)

        accounts.open("io")
        while accounts.read_next():
            if bytes(accounts.buf[0:4]) == buyer_id:
                apply_amount(accounts.buf, 24, ws_amount, "sub")
                accounts.rewrite()
            if bytes(accounts.buf[0:4]) == seller_id:
                apply_amount(accounts.buf, 24, ws_amount, "add")
                accounts.rewrite()
        accounts.close()

        books.open("io")
        while books.read_next():
            if bytes(books.buf[0:4]) == book_id:
                books.buf[24:28] = buyer_id
                books.rewrite()
        books.close()

        transactions.open("extend")
        transactions.buf[0:4] = book_id
        transactions.buf[14:18] = seller_id
        transactions.buf[18:22] = buyer_id
        transactions.buf[4:14] = store_common_region(ws_amount, 2, 10, 0)
        transactions.write_record()
        transactions.close()

        display("Transaction completed successfully")
        stop_run(0)
    except CobolFileError as err:
        fatal_file_error(err)


if __name__ == "__main__":
    run()
