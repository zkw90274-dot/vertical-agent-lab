"""Focused tests for H2: Unicode-compatibility-aware ``locate_quote`` (N1 §3)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from real_datasheet_qa.common import locate_quote  # noqa: E402


def test_q082_ohm_sign_quote_matches_ohm_sign_page():
    # Real q082 case: page text carries U+2126 OHM SIGN, model quote U+03A9.
    page = (
        "G = 1 + (100 kΩ/ RG)\n"
        "The 100 kΩin Equation 1 comes from the sum of\n"
        "the two internal feedback resistors of A1 and A2."
    )
    quote = (
        "The 100 kΩin Equation 1 comes from the sum of the two internal "
        "feedback resistors of A1 and A2."
    )
    located = locate_quote(page, quote)
    assert located == (
        "The 100 kΩin Equation 1 comes from the sum of\n"
        "the two internal feedback resistors of A1 and A2."
    )
    assert located in page


def test_micro_sign_variants():
    page_mu = "Supply current 18 μA typical at 3.3 V."
    for quote in (
        "Supply current 18 µA typical at 3.3 V.",
        "Supply current 18 uA typical at 3.3 V.",
    ):
        located = locate_quote(page_mu, quote)
        assert located == page_mu
        assert located in page_mu
    page_micro = "Supply current 18 µA typical at 3.3 V."
    assert (
        locate_quote(page_micro, "Supply current 18 μA typical at 3.3 V.")
        == page_micro
    )


def test_degree_celsius_expansion_matches_ascii_degree_c():
    page = "Operating temperature range: -40 to 125℃."
    for quote in (
        "Operating temperature range: -40 to 125°C.",
        "Operating temperature range: -40 to 125℃.",
    ):
        located = locate_quote(page, quote)
        assert located == page
        assert located in page
    assert (
        locate_quote("Ambient 25°C max", "Ambient 25℃ max")
        == "Ambient 25°C max"
    )


def test_dash_and_fullwidth_variants():
    page = "Range: –40 to +125 °C, 50％ duty."
    located = locate_quote(page, "Range: -40 to +125 °C, 50% duty.")
    assert located == page
    assert located in page


def test_whitespace_insensitive_still_works():
    page = "Features\nSupply voltage: 2.7 V to\n5.5 V max.\nCurrent 100 mA."
    located = locate_quote(page, "Supply voltage: 2.7 V to 5.5 V max.")
    assert located == "Supply voltage: 2.7 V to\n5.5 V max."
    assert located in page
    cjk_page = "请注意，这些数据与显示值存在大约±25 %\n偏差。"
    located_cjk = locate_quote(cjk_page, "这些数据与显示值存在大约±25 %偏差。")
    assert located_cjk == "这些数据与显示值存在大约±25 %\n偏差。"
    assert located_cjk in cjk_page


def test_not_found_and_empty_quote_return_none():
    page = "The 100 kΩ resistor is internal."
    assert locate_quote(page, "not in page") is None
    assert locate_quote(page, "") is None
    assert locate_quote(page, "   \n\t ") is None
    # ordinary letter case is preserved (no case folding)
    assert locate_quote("Voltage regulator", "voltage regulator") is None
    # a different value does not match
    assert locate_quote(page, "The 1000 kΩ resistor is internal.") is None


def test_returned_slice_is_exact_substring_of_page():
    cases = [
        (
            "G = 1 + (100 kΩ/ RG)\nThe 100 kΩin Equation 1 comes from "
            "the sum of\nthe two internal feedback resistors.",
            "The 100 kΩin Equation 1 comes from the sum of the two internal "
            "feedback resistors.",
        ),
        (
            "ADC µV offset, 25℃ typical, –40–125 °C "
            "range, 50％.",
            "ADC uV offset, 25°C typical, -40-125 °C range, 50%.",
        ),
        (
            "Micro μA quiescent current\nand 10μF bypass capacitor.",
            "Micro uA quiescent current and 10µF bypass capacitor.",
        ),
    ]
    for page, quote in cases:
        located = locate_quote(page, quote)
        assert located is not None
        assert located in page
