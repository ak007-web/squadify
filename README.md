# Player Auction

Live player auction built with Flask. It uses SQLite locally by default, or PostgreSQL (including Supabase) when `DATABASE_URL` is set.

## Run it

```bash
pip install -r requirements.txt
python app.py                                       # Windows (PowerShell): python app.py
```

Open http://localhost:5000. The initial admin login is **9405681760** with password **admin760**. The app stores a password hash. Set `ADMIN_LOGIN` and `ADMIN_PASSWORD` in the environment to use different credentials. On startup, the configured credentials are applied to the existing admin account.

Other environment variables: `PORT` (default 5000), `SECRET_KEY`, `AUCTION_DB` (path to the SQLite file), and `DATABASE_URL` (Supabase PostgreSQL connection string).

For Supabase, copy the **Session pooler** connection string from the project's **Connect** dialog and set it as `DATABASE_URL`. Session pooler works from IPv4-only hosts such as Render. Keep this value private.

To let other people join from their phones, run it on a server (or on a laptop on the same Wi-Fi) and share the address.
For deployment, set `DATABASE_URL`, `SECRET_KEY`, `ADMIN_LOGIN`, and `ADMIN_PASSWORD` in the hosting provider. The app creates the schema and initial admin account on startup. Use HTTPS and a production server such as Gunicorn; Render start command: `gunicorn --workers 1 --threads 50 --bind 0.0.0.0:$PORT app:app`.

## How it works

1. **Players** register with name, WhatsApp number, category, password, and a portrait image. Images are stored in the database, visible to admins in the Players panel, and served publicly only while that player is live in the auction.
2. **Teams** register with a team name, owner name, phone and password.
3. **Admin** (Players page) approves each player and sets a **base price**; (Teams page) approves each team and sets its **purse**.
4. On auction day the admin opens **Live auction** and puts players on the block (pick one, or Random).
   - Team owners see the player, current bid and a **Bid** button. Every bid is calculated by the server at the same instant:
     next bid = base price (first bid) or current bid + increment, checked against the team's remaining purse and squad size.
   - Everyone watching sees bids, purses and squads update live.
   - Admin presses **SOLD** (highest bidder gets the player and their purse drops), **UNSOLD**, or **Undo last bid**.
   - **Re-auction unsold** puts unsold players back in the pool.
5. **Results & WhatsApp** (admin): each sold/unsold player has a button that opens WhatsApp with the message pre-filled
   (e.g. "you have been bought by Team X for ₹500"). Tap it, press send. Rows are marked as sent.
   Message wording is editable on the Overview page.

## Rules enforced by the server

- Bids can't exceed the team's remaining purse.
- Teams can't exceed the max squad size.
- A team can't outbid itself.
- Bid increments are tiered (e.g. `0:100` and `2000:200` = +100 until the bid reaches 2000, then +200).
- Two teams bidding at the same moment can't both win: each bid runs in its own database transaction.
- Admin removal permanently deletes a player's profile, registration, and bids. Removing a team deletes its account and bids, and returns its sold players to the available pool.

## Notes

- Live updates use Server-Sent Events (`/stream`), so no extra packages are needed.
- WhatsApp is **click-to-send**: nothing is sent automatically. To automate it later, replace `wa_link()` in `app.py`
  with a call to the WhatsApp Business Cloud API or Twilio.
- Back up `auction.db` after the event if you want a record of results.
