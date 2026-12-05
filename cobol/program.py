#!/usr/bin/env python3
import os

def main():
    base = os.path.dirname(os.path.abspath(__file__))
    input_path = os.path.join(base, "src", "INPUT.DAT")
    accounts_path = os.path.join(base, "data", "ACCOUNTS.DAT")
    books_path = os.path.join(base, "data", "BOOKS.DAT")
    trans_path = os.path.join(base, "data", "TRANSACTIONS.DAT")

    # Read input
    if not os.path.exists(input_path) or os.path.getsize(input_path) == 0:
        print("Error: Input file is empty")
        return

    with open(input_path, "rb") as f:
        input_data = f.read()

    # Pad to at least 22 bytes if short
    if len(input_data) < 22:
        input_data = input_data.ljust(22, b' ')

    buyer_id = input_data[0:4].decode('latin1')
    seller_id = input_data[4:8].decode('latin1')
    book_id = input_data[8:12].decode('latin1')
    amount_str = input_data[12:22].decode('latin1').strip()
    try:
        amount = int(amount_str) if amount_str else 0
    except ValueError:
        amount = 0

    # Validate
    buyer_found = False
    seller_found = False
    book_found = False
    valid_owner = False

    # Accounts
    if os.path.exists(accounts_path):
        with open(accounts_path, "rb") as f:
            acc_data = f.read()
        rec_len = 34
        for i in range(0, len(acc_data), rec_len):
            rec = acc_data[i:i+rec_len]
            if len(rec) < rec_len:
                break
            acc_id = rec[0:4].decode('latin1')
            if acc_id == buyer_id:
                buyer_found = True
            if acc_id == seller_id:
                seller_found = True

    # Books
    if os.path.exists(books_path):
        with open(books_path, "rb") as f:
            book_data = f.read()
        rec_len = 28
        for i in range(0, len(book_data), rec_len):
            rec = book_data[i:i+rec_len]
            if len(rec) < rec_len:
                break
            b_id = rec[0:4].decode('latin1')
            owner = rec[24:28].decode('latin1')
            if b_id == book_id:
                book_found = True
                if owner == seller_id:
                    valid_owner = True

    print(" ")  # as in COBOL

    if buyer_found and seller_found and book_found and valid_owner:
        # Process
        # Update accounts
        with open(accounts_path, "rb") as f:
            acc_data = bytearray(f.read())
        rec_len = 34
        for i in range(0, len(acc_data), rec_len):
            if i + rec_len > len(acc_data):
                break
            acc_id = acc_data[i:i+4].decode('latin1')
            bal_str = acc_data[i+24:i+34].decode('latin1')
            try:
                bal = int(bal_str)
            except:
                bal = 0
            if acc_id == buyer_id:
                bal -= amount
            if acc_id == seller_id:
                bal += amount
            # format back, assume non-negative, 10 digits
            new_bal = f"{max(0, bal):010d}".encode('latin1')
            acc_data[i+24:i+34] = new_bal[:10]
        with open(accounts_path, "wb") as f:
            f.write(acc_data)

        # Update books
        with open(books_path, "rb") as f:
            book_data = bytearray(f.read())
        rec_len = 28
        for i in range(0, len(book_data), rec_len):
            if i + rec_len > len(book_data):
                break
            b_id = book_data[i:i+4].decode('latin1')
            if b_id == book_id:
                book_data[i+24:i+28] = buyer_id.encode('latin1')
        with open(books_path, "wb") as f:
            f.write(book_data)

        # Append transaction
        trans_rec = book_id.encode('latin1') + f"{amount:010d}".encode('latin1') + seller_id.encode('latin1') + buyer_id.encode('latin1')
        with open(trans_path, "ab") as f:
            f.write(trans_rec)

        print("Transaction completed successfully")
    else:
        print("Transaction failed due to validation errors")

if __name__ == "__main__":
    main()
