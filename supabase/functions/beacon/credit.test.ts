// Run with: node --test supabase/functions/beacon/credit.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  callerId,
  cost,
  CREDIT_USD,
  DAILY_CEILING_USD,
  DAILY_SPEECH_CEILING_CHARACTERS,
  isDevice,
  refusal,
  SPEECH_CHARACTERS,
  speechRefusal,
  streamedUsage,
} from "./credit.ts";

test("a typical Opus step with a cached prompt and a screenshot costs a few cents", () => {
  const usage = { input_tokens: 1800, cache_read_input_tokens: 9000, cache_creation_input_tokens: 0, output_tokens: 150 };
  const spent = cost("claude-opus-5-5", usage);
  console.log("one step:", spent);
  assert.ok(Math.abs(spent - (1800 * 4 + 9000 * 0.2 + 150 * 20) / 1e6) < 1e-12);
});

test("a cache write is charged at the write price, not the input price", () => {
  assert.equal(cost("claude-opus-5-5", { cache_creation_input_tokens: 1_000_000 }), 5);
});

test("Haiku prompts over 100K tokens cost five times as much, so a long prompt cannot ride the cheap rate", () => {
  assert.equal(cost("claude-haiku-5-5", { input_tokens: 100_000 }), 0.01);
  assert.equal(cost("claude-haiku-5-5", { input_tokens: 100_001 }), 100_001 * 0.1 * 5 / 1e6);
});

test("missing usage fields count as zero", () => {
  assert.equal(cost("claude-haiku-5-5", {}), 0);
});

test("only random (version 4) UUIDs are device ids", () => {
  assert.ok(isDevice("00000000-0000-4000-8000-000000000000"));
  for (const bad of [null, "", "sk-ant-key", "00000000-0000-1000-8000-000000000000", "AAAAAAAA-0000-4000-8000-000000000000"]) {
    assert.equal(isDevice(bad), false, String(bad));
  }
});

test("a device is refused once it reaches its credit, and everyone once the day's ceiling is reached", () => {
  assert.equal(refusal(CREDIT_USD - 0.01, 0), null);
  assert.equal(refusal(CREDIT_USD, 0)?.status, 402);
  assert.equal(refusal(0, DAILY_CEILING_USD)?.status, 503);
});

test("speech is refused once a line would take a device past its share, or everyone past the day's ceiling", () => {
  assert.equal(speechRefusal(SPEECH_CHARACTERS - 100, 0, 100), null);
  assert.equal(speechRefusal(SPEECH_CHARACTERS - 100, 0, 101)?.status, 402);
  assert.equal(speechRefusal(0, DAILY_SPEECH_CEILING_CHARACTERS - 100, 100), null);
  assert.equal(speechRefusal(0, DAILY_SPEECH_CEILING_CHARACTERS - 100, 101)?.status, 503);
  console.log(speechRefusal(SPEECH_CHARACTERS, DAILY_SPEECH_CEILING_CHARACTERS, 1));
});

test("the device id is read from x-api-key or, as the Anthropic SDK sends it, a Bearer token", () => {
  const id = "00000000-0000-4000-8000-000000000000";
  assert.equal(callerId(new Headers({ "x-api-key": id })), id);
  assert.equal(callerId(new Headers({ authorization: `Bearer ${id}` })), id);
  assert.equal(callerId(new Headers({ authorization: `Basic ${id}` })), null);
  assert.equal(callerId(new Headers()), null);
});

test("a streamed reply's usage is read from its events, even when an event is split across chunks", async () => {
  const events = [
    'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":4,"cache_read_input_tokens":5000,',
    '"output_tokens":1}}}\n\nevent: content_block_delta\ndata: {"type":"content_block_delta","delta":{"text":"Hi"}}\n\n',
    'event: message_delta\ndata: {"type":"message_delta","usage":{"output_tokens":42}}\n\n',
  ];
  const encoder = new TextEncoder();
  const stream = new ReadableStream({ start(controller) { events.forEach((part) => controller.enqueue(encoder.encode(part))); controller.close(); } });
  const usage = await streamedUsage(stream);
  console.log(usage);
  assert.deepEqual(usage, { input_tokens: 4, cache_read_input_tokens: 5000, output_tokens: 42 });
});
