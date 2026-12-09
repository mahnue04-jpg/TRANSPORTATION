import assert from "node:assert/strict";
import test from "node:test";
import { gateToken, pilotOrigin } from "../lib/forward.js";

test("pilot origin defaults to private growth pilot host", () => {
  const prev = process.env.NOVA_GROWTH_PILOT_ORIGIN;
  delete process.env.NOVA_GROWTH_PILOT_ORIGIN;
  try {
    assert.equal(pilotOrigin(), "https://nova-growth-pilot.apps.grok.bot");
  } finally {
    if (prev !== undefined) process.env.NOVA_GROWTH_PILOT_ORIGIN = prev;
  }
});

test("gate token is empty until bound", () => {
  const prev = process.env.NOVA_GROWTH_APP_GATE_TOKEN;
  delete process.env.NOVA_GROWTH_APP_GATE_TOKEN;
  try {
    assert.equal(gateToken(), "");
  } finally {
    if (prev !== undefined) process.env.NOVA_GROWTH_APP_GATE_TOKEN = prev;
  }
});
