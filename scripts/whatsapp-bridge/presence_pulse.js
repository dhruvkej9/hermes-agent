/**
 * Show the linked device as active once a day.
 *
 * The bridge connects with `markOnlineOnConnect: false`, and Baileys then reports it "unavailable", so
 * WhatsApp never sees this device used. WhatsApp unlinks companion devices after about 30 days of inactivity
 * without saying what counts as activity; announcing "available" for a moment is what an opened WhatsApp Web
 * tab does. Staying available is not an option: the phone gets no notifications while a companion is online.
 */

export const PULSE_INTERVAL_MS = 24 * 60 * 60 * 1000;
export const PULSE_ONLINE_MS = 10 * 1000;
export const PULSE_CHECK_MS = 60 * 60 * 1000;

/** `tick()` goes online for a moment when a day has passed since the last time that worked. */
export function createPresencePulse({ now = Date.now, wait = (ms) => new Promise((done) => setTimeout(done, ms)), log = console.warn } = {}) {
  let lastPulse = -Infinity;
  let running = false;
  return async function tick(sock) {
    // Baileys drops a presence update until the account's display name has synced.
    if (running || !sock?.user?.name || now() - lastPulse < PULSE_INTERVAL_MS) return false;
    running = true;
    try {
      await sock.sendPresenceUpdate('available');
      lastPulse = now();
      await wait(PULSE_ONLINE_MS);
      await sock.sendPresenceUpdate('unavailable');
      return true;
    } catch (err) {
      log(`[bridge] daily presence update failed: ${err?.message || err}`);
      return false;
    } finally {
      running = false;
    }
  };
}
