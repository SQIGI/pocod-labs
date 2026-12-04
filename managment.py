
import sqlite3
import logging

from contextlib import asynccontextmanager
from contextlib import closing
from decimal import Decimal
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field


# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger("manager-service")

DATABASE = "transactions.db"


# Инициализация базы данных
def init_db():
    with closing(sqlite3.connect(DATABASE)) as conn:
        with conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS transactions (
                    id INTEGER PRIMARY KEY,
                    account TEXT NOT NULL,
                    amount TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("Manager Service started")
    yield


app = FastAPI(
    title="Manager Service",
    version="1.0.0",
    lifespan=lifespan
)


# Модель финансовой проводки
class Transaction(BaseModel):
    id: int = Field(gt=0)
    account: str = Field(min_length=1, max_length=50)
    amount: Decimal = Field(
        gt=0,
        max_digits=18,
        decimal_places=2
    )


# Модель входящего запроса
class TransactionRequest(BaseModel):
    transactions: list[Transaction] = Field(min_length=1)


# Проверка доступности микросервиса
@app.get("/health")
def health_check():
    return {
        "service": "manager-service",
        "status": "UP"
    }


# Приём и обработка проводок
@app.post("/api/v1/transactions")
def process_transactions(request: TransactionRequest):

    accepted = []
    rejected = []

    with closing(sqlite3.connect(DATABASE)) as conn:
        with conn:
            for transaction in request.transactions:

                cursor = conn.execute("""
                    INSERT INTO transactions
                        (id, account, amount)
                    VALUES (?, ?, ?)
                    ON CONFLICT(id) DO NOTHING
                """, (
                    transaction.id,
                    transaction.account,
                    str(transaction.amount)
                ))

                # Проверка результата вставки
                if cursor.rowcount == 0:
                    rejected.append({
                        "id": transaction.id,
                        "reason": "DUPLICATE_TRANSACTION"
                    })

                    logger.warning(
                        "Duplicate transaction: %s",
                        transaction.id
                    )

                    continue

                accepted.append(transaction.id)

                logger.info(
                    "Transaction accepted: %s",
                    transaction.id
                )

    return {
        "status": "PROCESSED",
        "total": len(request.transactions),
        "accepted_count": len(accepted),
        "rejected_count": len(rejected),
        "accepted": accepted,
        "rejected": rejected
    }


# Получение всех проводок
@app.get("/api/v1/transactions")
def get_transactions():

    with closing(sqlite3.connect(DATABASE)) as conn:
        conn.row_factory = sqlite3.Row

        rows = conn.execute(
            "SELECT * FROM transactions"
        ).fetchall()

        return [dict(row) for row in rows]


# Получение проводки по идентификатору
@app.get("/api/v1/transactions/{transaction_id}")
def get_transaction(transaction_id: int):

    with closing(sqlite3.connect(DATABASE)) as conn:
        conn.row_factory = sqlite3.Row

        row = conn.execute(
            "SELECT * FROM transactions WHERE id = ?",
            (transaction_id,)
        ).fetchone()

        if row is None:
            raise HTTPException(
                status_code=404,
                detail="Transaction not found"
            )

        return dict(row)
