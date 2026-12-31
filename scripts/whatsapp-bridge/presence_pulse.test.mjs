import test from 'node:test';
import assert from 'node:assert/strict';

import { createPresencePulse, PULSE_INTERVAL_MS } from './presence_pulse.js';

function setup({ fail = false } = {}) {
  const sent = [];
  const state = { time: 0, fail };
  const sock = {
    user: { name: 'Hermes' },
    async sendPresenceUpdate(type) {
      if (state.fail) throw new Error('Connection Closed');
      sent.push(type);
    },
  };
  const tick = createPresencePulse({ now: () => state.time, wait: async () => { sent.push('wait'); }, log: () => {} });
  return { sent, state, sock, tick };
}

const PULSE = ['available', 'wait', 'unavailable'];

test('goes online for a moment, then not again until a day has passed', async () => {
  const { sent, state, sock, tick } = setup();
  await tick(sock);
  state.time = PULSE_INTERVAL_MS - 1;
  await tick(sock);
  assert.deepEqual(sent, PULSE);
  state.time = PULSE_INTERVAL_MS;
  await tick(sock);
  assert.deepEqual(sent, [...PULSE, ...PULSE]);
});

test('a failed attempt is retried at the next check', async () => {
  const { sent, state, sock, tick } = setup({ fail: true });
  assert.equal(await tick(sock), false);
  state.fail = false;
  assert.equal(await tick(sock), true);
  assert.deepEqual(sent, PULSE);
});

test('waits for the account name, which Baileys needs to send presence', async () => {
  const { sent, sock, tick } = setup();
  await tick({ ...sock, user: {} });
  assert.deepEqual(sent, []);
  await tick(sock);
  assert.deepEqual(sent, PULSE);
});

test('two checks at once send one update', async () => {
  const { sent, sock, tick } = setup();
  await Promise.all([tick(sock), tick(sock)]);
  assert.deepEqual(sent, PULSE);
});
