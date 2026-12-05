#!/usr/bin/env python3
"""Re-implementation of the COBOL BOOKFORUM program in Python."""
import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
INPUT_FILE = os.path.join(SCRIPT_DIR, "src", "INPUT.DAT")
ACCOUNTS_FILE = os.path.join(DATA_DIR, "ACCOUNTS.DAT")
BOOKS_FILE = os.path.join(DATA_DIR, "BOOKS.DAT")
TRANS_FILE = os.path.join(DATA_DIR, "TRANSACTIONS.DAT")

ACCOUNT_LEN = 34
BOOK_LEN = 28
TRANS_LEN = 22
INPUT_LEN = 22  # expected, but handle short

def read_records(path, rec_len):
    with open(path, "rb") as f:
        data = f.read()
    records = []
    for i in range(0, len(data) - rec_len + 1, rec_len):
        records.append(data[i:i + rec_len])
    return records

def main():
    # Read input
    if not os.path.exists(INPUT_FILE) or os.path.getsize(INPUT_FILE) == 0:
        print("Error: Input file is empty")
        return

    with open(INPUT_FILE, "rb") as f:
        input_data = f.read()

    if len(input_data) < 12:
        print("Error: Input file is empty")
        return

    buyer_id = input_data[0:4].decode("ascii", errors="replace")
    seller_id = input_data[4:8].decode("ascii", errors="replace")
    book_id = input_data[8:12].decode("ascii", errors="replace")
    amount_raw = input_data[12:]
    # Pad amount on the right with zeros to 10 digits (as observed in GnuCOBOL)
    amount_str = amount_raw.decode("ascii", errors="replace").ljust(10, "0")[:10]
    try:
        amount = int(amount_str)
    except ValueError:
        amount = 0

    # Load data
    accounts = read_records(ACCOUNTS_FILE, ACCOUNT_LEN)
    books = read_records(BOOKS_FILE, BOOK_LEN)

    # Validate
    buyer_found = any(rec[0:4].decode() == buyer_id for rec in accounts)
    seller_found = any(rec[0:4].decode() == seller_id for rec in accounts)
    book_found = False
    valid_owner = False
    for rec in books:
        if rec[0:4].decode() == book_id:
            book_found = True
            if rec[24:28].decode() == seller_id:
                valid_owner = True
            break

    if not (buyer_found and seller_found and book_found and valid_owner):
        print("Transaction failed due to validation errors")
        return

    # Update accounts
    new_accounts = bytearray()
    for rec in accounts:
        rec_b = bytearray(rec)
        acc_id = rec_b[0:4].decode()
        bal_str = rec_b[24:34].decode()
        balance = int(bal_str)
        if acc_id == buyer_id:
            balance -= amount
        if acc_id == seller_id:
            balance += amount
        # Unsigned 10-digit: wrap modulo 10**10 if negative
        if balance < 0:
            balance = balance % (10 ** 10)
        rec_b[24:34] = f"{balance:010d}".encode("ascii")
        new_accounts.extend(rec_b)
    with open(ACCOUNTS_FILE, "wb") as f:
        f.write(new_accounts)

    # Update book owner
    new_books = bytearray()
    for rec in books:
        rec_b = bytearray(rec)
        if rec_b[0:4].decode() == book_id:
            rec_b[24:28] = buyer_id.encode("ascii")
        new_books.extend(rec_b)
    with open(BOOKS_FILE, "wb") as f:
        f.write(new_books)

    # Append transaction
    trans = (
        book_id.encode("ascii")
        + f"{amount:010d}".encode("ascii")
        + seller_id.encode("ascii")
        + buyer_id.encode("ascii")
    )
    with open(TRANS_FILE, "ab") as f:
        f.write(trans)

    print("Transaction completed successfully")

if __name__ == "__main__":
    main()
