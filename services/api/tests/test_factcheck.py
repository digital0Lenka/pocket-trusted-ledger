from app.factcheck import check_text, collect_allowed, extract_amounts, extract_percents

FACTS = {
    "total_spend_usd": 188.91,
    "by_category": [
        {"category": "Groceries", "amount_usd": 115.38, "share_pct": 61.1, "change_pct": None},
        {"category": "Bills", "amount_usd": 50.26, "share_pct": 26.6},
    ],
    "recurring": [{"merchant": "Spotify", "last_amount_usd": 9.9}],
    "txn_count": 6,
}


def allowed():
    return collect_allowed(FACTS)


def test_extracts_dollar_amounts_with_commas_and_decimals():
    assert extract_amounts("You spent $1,234.50, then $9 and $0.99.") == [1234.50, 9.0, 0.99]


def test_extracts_percentages():
    assert extract_percents("That is 61.1% or 30 % of it") == [61.1, 30.0]


def test_collect_allowed_reads_only_usd_and_pct_keys():
    usd, pct = allowed()
    assert 188.91 in usd and 9.9 in usd
    assert 61.1 in pct
    assert 6 not in usd  # txn_count is not an amount


def test_text_with_only_verified_numbers_passes():
    usd, pct = allowed()
    res = check_text("You spent $188.91; Groceries was $115.38 (61.1%).", usd, pct)
    assert res.passed and not res.mismatches


def test_invented_amount_fails_and_is_reported():
    usd, pct = allowed()
    res = check_text("You spent $200.00 in total.", usd, pct)
    assert not res.passed
    assert res.mismatches == ["$200.00"]


def test_rounded_amount_is_rejected():
    usd, pct = allowed()
    assert not check_text("About $189 in total", usd, pct).passed


def test_amount_within_one_cent_is_accepted():
    usd, pct = allowed()
    assert check_text("Total $188.90", usd, pct).passed


def test_invented_percentage_fails():
    usd, pct = allowed()
    res = check_text("Groceries is 70% of spending", usd, pct)
    assert not res.passed and res.mismatches == ["70%"]


def test_negative_change_is_compared_by_magnitude():
    usd, pct = collect_allowed({"change_pct": -12.5})
    assert check_text("Spending is down 12.5%", usd, pct).passed


def test_declared_numbers_used_are_checked_too():
    usd, pct = allowed()
    assert check_text("ok", usd, pct, extra_values=[115.38, 61.1]).passed
    assert not check_text("ok", usd, pct, extra_values=[999.0]).passed


def test_user_supplied_target_can_be_echoed():
    usd, pct = collect_allowed(FACTS, extra_usd=(200,))
    assert check_text("To save $200 a month...", usd, pct).passed
