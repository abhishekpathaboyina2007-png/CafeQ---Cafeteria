# CaféQ — Campus Cafeteria Pre-Order System

Tech stack: **Flask + SQLAlchemy + SQLite + Bootstrap 5** (per provided document).

## Run
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py     # http://localhost:5000
```

## Demo Accounts (no password — pick from dropdown)
- Students (₹200 wallet each): Arjun Sharma, Priya Patel, Rahul Singh, Sneha Reddy, Kiran Mehta
- Vendor: Ravi Kumar

## Features
- Login screen matching CaféQ brand (cream + orange + dark navy)
- Menu with search, category pills, emoji thumbnails, eco-mode banner
- Cart with qty +/-, GST 5%, "you might also like" combo suggestion
- Checkout: wallet toggle, eco-toggle (green badge), Mock Pay / Razorpay test
- Signed pickup QR (itsdangerous) — tampered/expired QRs rejected
- Live order status polling (Paid → Ready → Picked)
- Vendor dashboard: stats cards, live queue, top dishes bar chart, eco tracker
- Vendor scan: html5-qrcode camera + manual entry
- Menu management CRUD
