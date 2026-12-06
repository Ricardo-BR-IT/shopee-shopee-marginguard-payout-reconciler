from __future__ import annotations
import pytest
from decimal import Decimal
from handler import execute_action, handle_webhook


def test_sync_shopee_payout_reconciliation_default() -> None:
    payload = {
        "partner_id": 2004891,
        "shop_id": 98214302,
        "frete_gratis_enabled": True,
        "standard_commission_pct": 14.0,
        "frete_gratis_commission_pct": 6.0,
        "fixed_fee_per_item_brl": 4.0,
        "target_roas_breakeven": 2.85,
        "kit_sku_id": "KIT-SHP-8892-PRO",
        "auto_reconcile_payouts": True,
        "gross_sales": 15420.50,
        "total_items_sold": 340,
        "reported_payout": 12224.40
    }
    tenant_ctx = {
        "access_token": "token_abc123",
        "partner_key": "secret_key_xyz"
    }

    result = execute_action("sync_shopee_payout_reconciliation", payload, tenant_ctx)

    assert result["action"] == "sync_shopee_payout_reconciliation"
    assert result["status"] == "success"
    assert result["shop_id"] == 98214302
    assert result["partner_id"] == 2004891
    assert "reconciliation_timestamp" in result

    metrics = result["metrics"]
    assert metrics["gross_sales_brl"] == 15420.50
    assert metrics["total_commission_pct"] == 20.0
    assert metrics["fixed_fees_brl"] == 1360.0
    assert metrics["auto_reconciled"] is True
    assert isinstance(metrics["commission_value_brl"], float)
    assert isinstance(metrics["calculated_net_payout_brl"], float)
    assert isinstance(metrics["payout_discrepancy_brl"], float)


def test_calculate_sku_kit_margin_and_ads_breakeven_edges() -> None:
    payload = {
        "partner_id": 111111,
        "shop_id": 222222,
        "selling_price": 189.90,
        "cogs": 72.50,
        "item_count_in_kit": 3,
        "standard_commission_pct": 14.0,
        "frete_gratis_enabled": False,
        "fixed_fee_per_item_brl": 4.0,
        "target_roas_breakeven": 3.10
    }
    tenant_ctx = {"access_token": "tok_987"}

    result = execute_action("calculate_sku_kit_margin_and_ads_breakeven", payload, tenant_ctx)

    assert result["action"] == "calculate_sku_kit_margin_and_ads_breakeven"
    assert result["status"] == "success"
    assert result["kit_sku_id"] == "KIT-SHP-8892-PRO"
    assert result["item_count_in_kit"] == 3

    breakdown = result["financial_breakdown"]
    assert breakdown["selling_price_brl"] == 189.90
    assert breakdown["cogs_brl"] == 72.50
    assert breakdown["total_fixed_fee_brl"] == 12.0
    assert isinstance(breakdown["net_margin_brl"], float)
    assert isinstance(breakdown["net_margin_pct"], float)
    assert isinstance(breakdown["breakeven_acos_pct"], float)
    assert isinstance(breakdown["is_ads_viable"], bool)


def test_audit_commission_and_fixed_fee_discrepancies_and_cnpj() -> None:
    payload = {
        "orders_audited": 500,
        "overcharged_items": 10,
        "avg_overcharge_per_item": 5.00,
        "cnpj_sample": "07.526.557/0001-00"
    }
    tenant_ctx = {}

    result = execute_action("audit_commission_and_fixed_fee_discrepancies", payload, tenant_ctx)

    assert result["action"] == "audit_commission_and_fixed_fee_discrepancies"
    assert result["status"] == "success"

    summary = result["audit_summary"]
    assert summary["orders_audited"] == 500
    assert summary["overcharged_items_detected"] == 10
    assert summary["total_recovered_margin_brl"] == 50.00
    assert summary["merchant_cnpj_valid"] is True
    assert isinstance(summary["pix_reconciliation_crc"], str)
    assert len(summary["pix_reconciliation_crc"]) == 4


def test_handle_webhook_routing() -> None:
    event_type = "orders/paid"
    payload = {
        "shop_id": 999888,
        "gross_sales": 5000.00,
        "total_items_sold": 100,
        "reported_payout": 3900.00
    }
    tenant_ctx = {"access_token": "webhook_token"}

    webhook_res = handle_webhook(event_type, payload, tenant_ctx)

    assert webhook_res["handled"] is True
    assert webhook_res["event_type"] == "orders/paid"
    assert webhook_res["routed_action"] == "sync_shopee_payout_reconciliation"
    assert "processed_at" in webhook_res

    exec_res = webhook_res["execution_result"]
    assert exec_res["status"] == "success"
    assert exec_res["shop_id"] == 999888


def test_edge_cases_and_invalid_inputs() -> None:
    # Test invalid CNPJ in audit
    payload_invalid_cnpj = {
        "cnpj_sample": "11111111111111"
    }
    res_cnpj = execute_action("audit_commission_and_fixed_fee_discrepancies", payload_invalid_cnpj, {})
    assert res_cnpj["audit_summary"]["merchant_cnpj_valid"] is False

    # Test unrecognized action falling back safely
    res_fallback = execute_action("unknown_action_type", {"shop_id": 123}, {})
    assert res_fallback["action"] == "unknown_action_type"
    assert res_fallback["status"] == "success"
    assert res_fallback["shop_id"] == 123

    # Test webhook with unmapped event type routing to default
    webhook_fallback = handle_webhook("unknown.event", {}, {})
    assert webhook_fallback["handled"] is True
    assert webhook_fallback["routed_action"] == "sync_shopee_payout_reconciliation"

    # Test zero/boundary values
    payload_zeros = {
        "gross_sales": 0,
        "total_items_sold": 0,
        "reported_payout": 0,
        "selling_price": 0,
        "cogs": 0
    }
    res_zeros = execute_action("sync_shopee_payout_reconciliation", payload_zeros, {})
    assert res_zeros["status"] == "success"
    assert res_zeros["metrics"]["gross_sales_brl"] == 0.0