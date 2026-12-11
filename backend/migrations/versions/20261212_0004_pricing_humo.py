"""pricing engine, provider sync, HUMO automatic payments

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-12 09:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AUTO_AMOUNT_OPEN = (
    "auto_card_id IS NOT NULL AND status IN ('awaiting_payment', 'pending_review', 'rejected')"
)


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=24)


def _ts(name: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    # --- pricing on categories and products
    op.add_column("categories", sa.Column("markup_percent", sa.Numeric(7, 2), nullable=True))
    op.add_column(
        "products",
        sa.Column(
            "bitrefill_packages",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
    )
    op.add_column(
        "products",
        sa.Column(
            "price_mode", _enum("pricemode", "markup", "manual"), server_default="manual",
            nullable=False,
        ),
    )
    op.add_column("products", sa.Column("markup_percent", sa.Numeric(7, 2), nullable=True))
    op.add_column("products", sa.Column("cost_amount", sa.String(32), nullable=True))
    op.add_column("products", sa.Column("cost_currency", sa.String(8), nullable=True))
    op.add_column(
        "products",
        sa.Column("provider_available", sa.Boolean(), server_default="true", nullable=False),
    )
    op.add_column(
        "products", sa.Column("provider_synced_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("products", sa.Column("provider_error", sa.String(64), nullable=True))
    op.add_column(
        "products", sa.Column("price_updated_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "products", sa.Column("unprofitable_since", sa.DateTime(timezone=True), nullable=True)
    )

    # --- one card list for receipt and automatic payments
    op.add_column(
        "payment_cards", sa.Column("label", sa.String(64), server_default="", nullable=False)
    )
    op.add_column(
        "payment_cards",
        sa.Column("auto_enabled", sa.Boolean(), server_default="false", nullable=False),
    )
    # Data migration: existing HUMO cards can be watched by the listener.
    op.execute("UPDATE payment_cards SET auto_enabled = true WHERE card_type = 'humo'")

    # --- orders: exact amount, card for automatic matching, provider cost snapshot
    op.add_column(
        "orders",
        sa.Column(
            "pay_flow", _enum("payflow", "auto", "receipt"), server_default="receipt",
            nullable=False,
        ),
    )
    op.add_column("orders", sa.Column("pay_tiyin", sa.BigInteger(), nullable=True))
    op.add_column(
        "orders",
        sa.Column(
            "auto_card_id",
            sa.Integer(),
            sa.ForeignKey(
                "payment_cards.id",
                name="fk_orders_auto_card_id_payment_cards",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
    )
    op.add_column("orders", sa.Column("cost_amount", sa.String(32), nullable=True))
    op.add_column("orders", sa.Column("cost_currency", sa.String(8), nullable=True))
    op.execute("UPDATE orders SET pay_tiyin = total_tiyin")
    op.create_index(
        "uq_orders_auto_amount",
        "orders",
        ["auto_card_id", "pay_tiyin"],
        unique=True,
        postgresql_where=sa.text(AUTO_AMOUNT_OPEN),
    )

    op.create_table(
        "price_changes",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(32), nullable=False),
        sa.Column("admin_id", sa.BigInteger(), nullable=True),
        sa.Column("cost", sa.String(32), nullable=True),
        sa.Column("cost_currency", sa.String(8), nullable=True),
        sa.Column("rate", sa.String(32), nullable=True),
        sa.Column("cost_tiyin", sa.BigInteger(), nullable=True),
        sa.Column("old_price_tiyin", sa.BigInteger(), nullable=True),
        sa.Column("price_tiyin", sa.BigInteger(), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("markup_percent", sa.Numeric(7, 2), nullable=True),
        _ts("created_at"),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name="fk_price_changes_product_id_products",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_price_changes"),
    )
    op.create_index("ix_price_changes_product", "price_changes", ["product_id", "created_at"])

    op.create_table(
        "exchange_rates",
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("rate", sa.String(32), nullable=False),
        sa.Column("rate_date", sa.String(16), nullable=False),
        _ts("updated_at"),
        sa.PrimaryKeyConstraint("currency", name="pk_exchange_rates"),
    )

    op.create_table(
        "humo_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("api_id", sa.Integer(), nullable=False),
        sa.Column("api_hash_enc", sa.LargeBinary(), nullable=False),
        sa.Column("phone_masked", sa.String(32), nullable=False),
        sa.Column("session_enc", sa.LargeBinary(), nullable=True),
        sa.Column("tg_user_id", sa.BigInteger(), nullable=True),
        sa.Column("account_name", sa.String(128), server_default="", nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("connected_by", sa.BigInteger(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_humo_accounts"),
    )

    op.create_table(
        "humo_transactions",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("dedup_key", sa.String(64), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.Column("amount_tiyin", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("card_last4", sa.String(4), nullable=False),
        sa.Column("card_id", sa.Integer(), nullable=True),
        sa.Column("description", sa.String(128), nullable=True),
        sa.Column("performed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_enc", sa.LargeBinary(), nullable=True),
        sa.Column(
            "status",
            _enum("humotxstatus", "new", "matched", "unmatched", "attached", "ignored", "refunded"),
            nullable=False,
        ),
        sa.Column("reason", sa.String(32), nullable=True),
        sa.Column("order_id", sa.BigInteger(), nullable=True),
        sa.Column("suggested_order_id", sa.BigInteger(), nullable=True),
        sa.Column("handled_by", sa.BigInteger(), nullable=True),
        sa.Column("handled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.String(255), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.ForeignKeyConstraint(
            ["card_id"],
            ["payment_cards.id"],
            name="fk_humo_transactions_card_id_payment_cards",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name="fk_humo_transactions_order_id_orders",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_humo_transactions"),
        sa.UniqueConstraint("dedup_key", name="uq_humo_transactions_dedup_key"),
    )
    op.create_index("ix_humo_tx_status_created", "humo_transactions", ["status", "created_at"])
    op.create_index(op.f("ix_humo_transactions_card_last4"), "humo_transactions", ["card_last4"])
    op.create_index(op.f("ix_humo_transactions_order_id"), "humo_transactions", ["order_id"])
    op.create_index(op.f("ix_humo_transactions_status"), "humo_transactions", ["status"])

    # --- settings: card rotation flag → strategy; manual USD rate → manual rate table
    op.execute(
        "INSERT INTO settings (key, value) "
        "SELECT 'card_strategy', to_jsonb('round_robin'::text) FROM settings "
        "WHERE key = 'card_rotation' AND value = 'true'::jsonb "
        "ON CONFLICT (key) DO NOTHING"
    )
    op.execute(
        "INSERT INTO settings (key, value) "
        "SELECT 'fx_manual_rates', jsonb_build_object('USD', value) FROM settings "
        "WHERE key = 'usd_uzs_rate' AND value <> '0'::jsonb "
        "ON CONFLICT (key) DO NOTHING"
    )
    op.execute("DELETE FROM settings WHERE key IN ('card_rotation', 'usd_uzs_rate')")


def downgrade() -> None:
    op.execute(
        "INSERT INTO settings (key, value) "
        "SELECT 'card_rotation', 'true'::jsonb FROM settings "
        "WHERE key = 'card_strategy' AND value <> to_jsonb('primary'::text) "
        "ON CONFLICT (key) DO NOTHING"
    )
    op.execute(
        "DELETE FROM settings WHERE key IN ('card_strategy', 'fx_manual_rates', 'fx_mode', "
        "'fx_buffer_percent', 'payment_mode')"
    )
    for name in (
        "ix_humo_transactions_status",
        "ix_humo_transactions_order_id",
        "ix_humo_transactions_card_last4",
        "ix_humo_tx_status_created",
    ):
        op.drop_index(name, table_name="humo_transactions")
    op.drop_table("humo_transactions")
    op.drop_table("humo_accounts")
    op.drop_table("exchange_rates")
    op.drop_index("ix_price_changes_product", table_name="price_changes")
    op.drop_table("price_changes")
    op.drop_index("uq_orders_auto_amount", table_name="orders")
    for column in ("cost_currency", "cost_amount", "auto_card_id", "pay_tiyin", "pay_flow"):
        op.drop_column("orders", column)
    op.drop_column("payment_cards", "auto_enabled")
    op.drop_column("payment_cards", "label")
    for column in (
        "unprofitable_since",
        "price_updated_at",
        "provider_error",
        "provider_synced_at",
        "provider_available",
        "cost_currency",
        "cost_amount",
        "markup_percent",
        "price_mode",
        "bitrefill_packages",
    ):
        op.drop_column("products", column)
    op.drop_column("categories", "markup_percent")
