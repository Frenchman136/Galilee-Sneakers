# Galilee Sneakers: a shoe shop for Kampala and Nairobi

Online shop + shop-counter till + owner dashboard, in one Django project (Django, Tailwind, vanilla Motion, its own REST API).
Prices and stock per country (Uganda UGX, Kenya KES), delivery areas, order tracking, cost and profit, reports with the shop stamp.

* **Run it on your computer:** section 1 below.
* **Put it on a VPS (your own server):** open `DEPLOY.md`.
* **How the owner and the shop assistant use it:** section 2.

---

## 1. Run it on your computer (about 5 minutes)

You need **Python 3.12 or newer** (python.org/downloads; on Windows tick "Add Python to PATH").

**Windows (PowerShell), inside this folder:**
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```
**Mac / Linux:** the same, but `source venv/bin/activate` and `cp .env.example .env`.

Open http://localhost:8000/ for the shop and http://localhost:8000/admin/ for the manager.

| Demo login | Password | Can do |
|---|---|---|
| `owner` | `owner12345` | everything, including money, cost, profit and reports |
| `staff` | `staff12345` | orders, stock, products. No money figures |
| `assistant` | `assistant12345` | sell in the shop, look up orders and stock. Nothing else |

Change these (admin > Users) before going live. `python manage.py seed_demo --reset` wipes the demo data and starts again.

**Check that everything is set up properly:**
```
python manage.py doctor
python manage.py test
```
`doctor` tells you in plain words what to fix (database, photos, files, missing costs, settings). `test` runs the 41 automatic tests.

**Optional: test with PostgreSQL like the live server.** Install Docker, run `docker compose up -d`, and put this in `.env`:
`DATABASE_URL=postgres://galilee:galilee@localhost:5432/galilee`, then `python manage.py migrate` and `seed_demo` again.
Without it, the project uses a simple SQLite file, which is fine for trying things out.

**If you used an earlier copy:** open your `.env` and set `SHOP_NAME=Galilee Sneakers`, then run `python manage.py migrate`
(this also updates the shop name, phone and email stored in the database).

---

## 2. Using the admin

**Dashboard** (the first page): a greeting, today's profit in one sentence, big buttons (Sell in shop, Receive stock, Add shoes,
Add expense, Reports), a short "needs your attention" list, an interactive sales graph (tap a bar to see that day), the monthly
goal ring, top earners, shoes that are not selling, and a live feed of what just happened.

**Add a shoe:** Shoes > Add. Under *Prices* type what you **paid** (Cost), then choose how to set the price:
*I type the selling price* · *Cost + profit amount* · *Cost + profit %*. The price and your profit show live as you type.
Add photos (at least 800 px wide) and choose the Size type once. Then use **Receive stock** to add pairs.

**Receive stock:** pick the shoe, type how many pairs came in each size and what you paid per pair. If the same shoe comes again at a
different price, the cost becomes the average, so profit stays correct. Every change is kept in *Stock history*.

**Sell in shop:** tap a shoe, tap the size, change the price if the customer bargained, choose how they paid, press *Record sale*.
Stock goes down, a receipt with the shop stamp opens for printing, and the sale is counted in profit. A sale entered by mistake can be
**undone** from the list at the bottom (the pairs go back on the shelf). Selling below cost is allowed but flagged for the owner.
You can enter a sale from an earlier day under "Customer name, phone or earlier date".

**Online orders:** Orders. Move each order forward (confirm, pack, out for delivery, delivered). Confirming takes stock off;
cancelling puts it back. Customers get SMS/email (printed in the terminal until real providers are connected) with their tracking link.

**Expenses:** rent, transport, ads, riders. They are subtracted from profit on the dashboard and in reports.

**Reports:** Reports > choose the month and country > Open PDF, Download PDF or Spreadsheet (CSV): Sales and profit report, Sales list,
Stock report, Expenses report, Orders report. Every report has the shop name, logo, contact details, the period, who prepared it and when,
and ends with a signature line and the **shop stamp**.

**Your own stamp and logo:** Site settings > Receipts and reports > upload your logo and stamp (PNG with a clear background works best).
Until then, the built-in Galilee logo and stamp (`static/brand/`) are used.

**Footer social icons:** Site settings > Social media: paste your Instagram, TikTok (and Facebook) links. The icons are already in the footer;
they become clickable once a link is saved.

**Monthly goal:** Countries > Uganda > Dashboard goal.

**Who sees what:** *Owner* = everything. *Staff* = orders, stock, products (no cost, profit or reports). *Shop assistant* = the till, and
looking up orders and stock. Cost prices are never sent to staff or assistants' browsers, and never appear in the website or API.

---

## 3. Photos

Photos are stored on the server disk in the `media/` folder (set `MEDIA_ROOT` in `.env` to move it). Every upload is turned into WebP sizes
(200 to 1600 px). Supabase Storage is still supported as an option (set the `SUPABASE_*` values in `.env`) but is not needed.

## 4. The API (for your future mobile app)

```
GET  /api/countries/        currencies, payment methods, delivery areas
GET  /api/categories/?country=ug
GET  /api/brands/?country=ug
GET  /api/products/?country=ug&category=sneakers&size=42&color=Blue&brand=urban-step&min_price=100000&on_sale=1&sort=price&page=2
GET  /api/products/<slug>/?country=ug      (also /related/)
POST /api/stock-alerts/     {variant_id, contact, country}
GET/POST/PATCH/DELETE /api/cart/ ...       the bag (tied to the visitor's session)
GET  /api/orders/<token>/   order status by the customer's secret tracking token
```
Prices are whole numbers in the country's currency. Exact stock numbers and costs are never exposed. Draft and archived products never appear.

## 5. Changing the design (optional, needs Node)

The built CSS is committed (`static/css/site.css`). To edit Tailwind classes or `static/src/input.css`: `npm install` then `npm run watch:css`.
JavaScript is in `static/js/app.js`; animation uses Motion (`static/js/vendor/motion.js`). Pages work without JavaScript.
The admin's look is `static/admin/galilee.css`; the graphs use `static/admin/chart.umd.js` (Chart.js, included, no internet needed).

## 6. Going live

Follow `DEPLOY.md` (PostgreSQL + gunicorn + nginx + free https on your own VPS, with daily backups). Short checklist:
real domain and https · `DEBUG=False` · long `SECRET_KEY` and `PAYMENT_WEBHOOK_SECRET` · a less obvious `ADMIN_URL` ·
demo logins deleted · real WhatsApp numbers (Countries) · real delivery fees · real pages (About, Delivery, Returns, Privacy, Terms) ·
your own stamp and logo uploaded · backups running and one restore tested · `python manage.py doctor` shows no FIX lines.

## 7. What is built, and what is honestly not

Built and tested: catalog, per-country prices and cost, filters and search, product pages with size picker and "notify me when back",
bag, checkout, cash on delivery, order lifecycle with stock rules, customer tracking page, the shop till with receipts and undo, receive
stock with average cost, expenses, profit dashboard with interactive graphs, PDF and CSV reports with stamp, owner/staff/assistant
roles, sitemap/robots/structured data, 41 automatic tests.

**Not included / not verified**
* **Real payments.** Only a *mock* provider exists (a "pretend phone" page in development; in production the shop takes cash on delivery).
  Connecting MTN MoMo / Airtel Money (for example through Flutterwave) or M-Pesa means writing one provider class in `payments/providers.py`
  and mapping the gateway's webhook in `payments/views.py` (instructions at the top of the file). Signature check, duplicate protection and
  the amount check are already tested. You need a registered payment account and its keys first.
* **Real SMS.** Messages are printed in the terminal (`core/notify.py`). Plug in a provider such as Africa's Talking behind the same function.
* **Email** works as soon as the `EMAIL_*` values are set in `.env`.
* **The VPS guide was not run on a real server** by the person who wrote it. Follow it step by step and expect to fix small details.
* The demo data is placeholder (names, prices, costs, stock, delivery fees, legal pages). Use only photos you own the rights to, and check each
  product is described accurately before selling.
* Customer accounts, reviews, discount codes, mobile-app login and Rwanda / DR Congo are future work.
* Costs are entered per country in that country's currency. There is no currency conversion, and Uganda and Kenya are never added together.

## Adding a country

Admin > Countries > Add (code, name, currency, phone prefix, payment methods), then Delivery areas for it, then a price per shoe in that
country. It appears in the country switcher and API automatically. Mobile-number checks are built for Uganda and Kenya.

## Folder map

`config/` settings and URLs · `core/` countries, delivery areas, pages, SMS/email, branding, `doctor` check · `catalog/` shoes, photos, API,
storefront · `inventory/` stock history and alerts · `orders/` bag, checkout, orders, tracking, profit logic · `payments/` payment providers and
webhook · `dashboard/` home page numbers, till, receive stock, reports · `templates/`, `static/` the look (`static/brand/` logo and stamp) ·
`deploy/` server files · `seed_data/` demo photos.
