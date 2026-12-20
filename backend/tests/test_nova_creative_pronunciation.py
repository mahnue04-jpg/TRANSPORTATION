"""Brand pronunciation stays separate from caption spelling."""

from __future__ import annotations

import pytest

from app.core.nova.creative_studio.local_voice import piper_bin, verify_amicor_pronunciation
from app.core.nova.creative_studio.pronunciation import apply_pronunciation, pronunciation_dictionary


def test_dictionary_speaks_amicor_and_keeps_caption_spelling():
    result = apply_pronunciation("Welcome to AMICOR. Visit getamicor.com today.")
    assert result["caption_script"] == "Welcome to AMICOR. Visit getamicor.com today."
    assert "Ah-mih-kor" in result["spoken_script"]
    assert "AMICOR" not in result["spoken_script"]
    assert "AH-mih-kor" not in result["caption_script"]


def test_customer_brand_can_be_added_to_the_dictionary():
    extra = {"Northwind": {"caption": "Northwind", "spoken": "North wind", "approved": "NORTH-wind"}}
    dictionary = pronunciation_dictionary(extra)
    assert dictionary["Northwind"]["spoken"] == "North wind"
    spoken = apply_pronunciation("Call Northwind today.", extra)
    assert spoken["spoken_script"] == "Call North wind today."
    assert spoken["caption_script"] == "Call Northwind today."


def test_piper_pronounces_amicor_as_ah_mih_kor():
    if not piper_bin().is_file():
        pytest.skip("local Piper engine is not installed in this environment")
    checked = verify_amicor_pronunciation()
    assert checked["caption_preserves_amicor"] is True
    assert checked["spoken_as_letter_names"] is False
    assert checked["matches_ah_mih_kor"] is True
    assert "AMICOR" in checked["caption_script"]
