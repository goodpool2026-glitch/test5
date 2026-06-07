# 🌊 AquaShop — Railway Deployment

Інтернет-магазин на FastAPI + PostgreSQL, готовий до деплою на Railway.

## Швидкий деплой на Railway

### Крок 1 — Завантажте проект на GitHub

```bash
git init
git add .
git commit -m "Initial AquaShop commit"
git remote add origin https://github.com/YOUR_USER/aquashop.git
git push -u origin main
```

### Крок 2 — Створіть проект на Railway

1. Зайдіть на [railway.app](https://railway.app) → **New Project**
2. Виберіть **Deploy from GitHub repo** → оберіть ваш репозиторій
3. Railway автоматично визначить Python та запустить проект

### Крок 3 — Додайте PostgreSQL

1. У проекті Railway → **+ New** → **Database** → **PostgreSQL**
2. Перейдіть у сервіс вашого застосунку → **Variables**
3. Змінна `DATABASE_URL` додасться **автоматично**

### Крок 4 — Імпортуйте каталог

Встановіть [Railway CLI](https://docs.railway.app/develop/cli):

```bash
npm install -g @railway/cli
railway login
railway link   # оберіть ваш проект
```

Запустіть імпорт YML-каталогу:

```bash
railway run python3 scripts/import_yml.py yml_catalog.txt
```

### Крок 5 — Готово! 🎉

Ваш магазин доступний за адресою, яку Railway видає автоматично у форматі:
`https://aquashop-production.up.railway.app`

---

## Локальна розробка

```bash
# Встановлення залежностей
pip install -r requirements.txt

# Налаштуйте .env (скопіюйте з .env.example)
cp .env.example .env
# Відредагуйте DATABASE_URL (можна залишити SQLite для локального тестування)

# Запуск сервера
uvicorn main:app --reload --port 8000

# Імпорт каталогу
python3 scripts/import_yml.py /шлях/до/catalog.yml
```

Відкрийте: **http://localhost:8000**

---

## Структура проекту

```
aquashop/
├── main.py                  ← FastAPI застосунок (всі API endpoints)
├── requirements.txt         ← Python залежності
├── Procfile                 ← Railway/Heroku команда запуску
├── railway.toml             ← Railway конфігурація
├── .env.example             ← Приклад змінних оточення
│
├── db/
│   ├── database.py          ← SQLAlchemy підключення до БД
│   ├── models.py            ← Моделі таблиць
│   └── __init__.py
│
├── scripts/
│   └── import_yml.py        ← Імпорт YML-каталогу
│
└── static/
    ├── index.html           ← Фронтенд магазину
    ├── css/shop.css         ← Стилі
    └── js/shop.js           ← JavaScript логіка
```

---

## API Endpoints

| Метод  | URL                        | Опис                          |
|--------|----------------------------|-------------------------------|
| GET    | `/api/health`              | Перевірка стану сервера       |
| GET    | `/api/stats`               | Статистика магазину           |
| GET    | `/api/categories`          | Дерево категорій              |
| GET    | `/api/vendors`             | Список виробників з кількістю |
| GET    | `/api/products`            | Список товарів (з фільтрами)  |
| GET    | `/api/products/{id}`       | Деталі товару + фото + параметри |
| GET    | `/api/cart`                | Вміст кошика                  |
| POST   | `/api/cart`                | Додати товар до кошика        |
| PUT    | `/api/cart`                | Змінити кількість / видалити  |
| DELETE | `/api/cart`                | Очистити кошик                |
| POST   | `/api/orders`              | Оформити замовлення           |
| GET    | `/api/orders/{id}`         | Деталі замовлення             |

### Параметри фільтрації `/api/products`

```
?page=1&per_page=24
&category_id=10
&availability=true          # true | false | preorder
&vendor=Bestway
&price_min=500&price_max=10000
&q=насос                    # текстовий пошук
&sort=price_asc             # price_asc | price_desc | name_asc | name_desc | default
```

---

## Змінні оточення Railway

| Змінна         | Опис                                      |
|----------------|-------------------------------------------|
| `DATABASE_URL` | PostgreSQL URL (Railway додає автоматично)|
| `PORT`         | Порт сервера (Railway виставляє сам)      |

---

## Автоматичний реімпорт каталогу

Щоб оновлювати каталог регулярно, додайте Railway Cron Job:

1. Railway → **+ New** → **Cron Job**
2. Schedule: `0 3 * * *` (щодня о 3:00)
3. Command: `python3 scripts/import_yml.py /app/catalog.yml`

Або завантажуйте файл через Railway Volume та запускайте вручну через CLI:
```bash
railway run python3 scripts/import_yml.py catalog.yml
```
