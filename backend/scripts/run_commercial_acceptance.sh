#!/usr/bin/env bash
# Offline commercial acceptance pack — no live payments/telephony/network hosts required.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
export NOVA_GROWTH_AGENT_ENABLED=true
export NOVA_GROWTH_AGENT_VOICE_SIMULATOR=true
export NOVA_GROWTH_AGENT_DEMO_MODE=true
export NOVA_GROWTH_SYNTHETIC_INQUIRY_HANDOFF=true

echo "== VoiceLedger commerce unittests =="
(cd "$ROOT/../TRANSPORTATION/voiceledger-commerce" 2>/dev/null || cd /agent/repos/TRANSPORTATION/voiceledger-commerce) && \
  python3 -m unittest discover -p 'test_*.py' -q

echo "== Growth focused acceptance =="
cd "$ROOT/backend"
python3 -m pytest -q \
  tests/test_nova_growth_nci_bridge.py \
  tests/test_nova_growth_receptionist_conversation_quality.py \
  tests/test_nova_commercial_products.py \
  tests/test_nova_growth_inquiry_crm_booking_journey.py \
  tests/test_nova_growth_voice_router_gates.py \
  tests/test_validate_growth_migration_head_script.py

echo "== Growth migration head validator =="
python3 scripts/validate_growth_migration_head.py

echo "ACCEPTANCE_PACK_OK"
