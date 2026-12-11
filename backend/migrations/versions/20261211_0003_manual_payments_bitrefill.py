"""manual card payments, receipts, delivery types and Bitrefill purchases

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11 15:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=24)


def upgrade() -> None:
    # --- products: how a paid order is fulfilled
    op.add_column(
        "products",
        sa.Column(
            "delivery_type",
            _enum("deliverytype", "stock", "bitrefill", "manual"),
            server_default="stock",
            nullable=False,
        ),
    )
    op.add_column("products", sa.Column("bitrefill_product_id", sa.String(128), nullable=True))
    op.add_column("products", sa.Column("bitrefill_package_id", sa.String(160), nullable=True))
    op.add_column("products", sa.Column("bitrefill_value", sa.String(32), nullable=True))
    op.add_column("products", sa.Column("bitrefill_name", sa.String(160), nullable=True))
    op.add_column("products", sa.Column("bitrefill_cost", sa.String(32), nullable=True))
    op.add_column("products", sa.Column("bitrefill_currency", sa.String(8), nullable=True))

    # --- orders: new lifecycle (pending → awaiting_payment) and review data
    op.execute("UPDATE orders SET status = 'awaiting_payment' WHERE status = 'pending'")
    op.add_column(
        "orders", sa.Column("card_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )
    op.add_column("orders", sa.Column("delivery_enc", sa.LargeBinary(), nullable=True))
    op.add_column("orders", sa.Column("reviewed_by", sa.BigInteger(), nullable=True))
    op.add_column("orders", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("reject_reason", sa.Text(), nullable=True))
    op.add_column("orders", sa.Column("attention_reason", sa.String(48), nullable=True))

    op.create_table(
        "payment_cards",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(32), nullable=False),
        sa.Column("holder_name", sa.String(128), nullable=False),
        sa.Column(
            "card_type",
            _enum("cardtype", "humo", "uzcard", "visa", "mastercard", "other"),
            nullable=False,
        ),
        sa.Column("bank", sa.String(64), server_default="", nullable=False),
        sa.Column("is_primary", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_cards")),
    )

    op.create_table(
        "receipts",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("order_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "status",
            _enum("receiptstatus", "pending", "approved", "rejected", "superseded"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("file_id", sa.String(256), nullable=True),
        sa.Column("file_path", sa.String(255), nullable=True),
        sa.Column("file_name", sa.String(128), nullable=True),
        sa.Column("mime_type", sa.String(64), nullable=True),
        sa.Column("reviewed_by", sa.BigInteger(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reject_reason", sa.Text(), nullable=True),
        sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "admin_messages",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_receipts_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_receipts_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_receipts")),
    )
    op.create_index(op.f("ix_receipts_order_id"), "receipts", ["order_id"])
    op.create_index("ix_receipts_status_created", "receipts", ["status", "created_at"])

    op.create_table(
        "bitrefill_purchases",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("order_id", sa.BigInteger(), nullable=False),
        sa.Column("product_id", sa.String(128), nullable=False),
        sa.Column("package_id", sa.String(160), nullable=True),
        sa.Column("value", sa.String(32), nullable=True),
        sa.Column(
            "status",
            _enum("purchasestatus", "creating", "pending", "complete", "failed", "uncertain"),
            nullable=False,
        ),
        sa.Column("invoice_id", sa.String(128), nullable=True),
        sa.Column(
            "bitrefill_order_ids",
            postgresql.ARRAY(sa.String(128)),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("invoice_status", sa.String(32), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("polls", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("raw_enc", sa.LargeBinary(), nullable=True),
        sa.Column("next_poll_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_bitrefill_purchases_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bitrefill_purchases")),
        sa.UniqueConstraint("order_id", name=op.f("uq_bitrefill_purchases_order_id")),
        sa.UniqueConstraint("invoice_id", name=op.f("uq_bitrefill_purchases_invoice_id")),
    )
    op.create_index(
        op.f("ix_bitrefill_purchases_next_poll_at"), "bitrefill_purchases", ["next_poll_at"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_bitrefill_purchases_next_poll_at"), table_name="bitrefill_purchases")
    op.drop_table("bitrefill_purchases")
    op.drop_index("ix_receipts_status_created", table_name="receipts")
    op.drop_index(op.f("ix_receipts_order_id"), table_name="receipts")
    op.drop_table("receipts")
    op.drop_table("payment_cards")
    for column in (
        "attention_reason",
        "reject_reason",
        "reviewed_at",
        "reviewed_by",
        "delivery_enc",
        "card_snapshot",
    ):
        op.drop_column("orders", column)
    op.execute(
        "UPDATE orders SET status = 'pending' "
        "WHERE status IN ('awaiting_payment', 'pending_review', 'rejected')"
    )
    op.execute(
        "UPDATE orders SET status = 'paid' WHERE status IN ('delivering', 'needs_attention')"
    )
    for column in (
        "bitrefill_currency",
        "bitrefill_cost",
        "bitrefill_name",
        "bitrefill_value",
        "bitrefill_package_id",
        "bitrefill_product_id",
        "delivery_type",
    ):
        op.drop_column("products", column)
