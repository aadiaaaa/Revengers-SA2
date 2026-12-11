// Phase 3 student exam lockdown (app-level only).
// - In the desktop app, Rust puts the main window into kiosk mode (full-screen,
//   always-on-top, no decorations, close/minimize disabled) and reports window events.
// - In both desktop and browser, the webview blocks clipboard, context menu and
//   in-app shortcuts, and reports focus loss / navigation attempts as incidents.
// OS-level shortcuts (Alt+Tab, Win key, Ctrl+Alt+Del) are NOT blocked; those are
// detected as focus loss and reported instead.
import { useEffect, useRef } from 'react';
import { studentApi, type LockdownEventType } from '../api/authClient';
import { IS_DESKTOP } from './apiBase';

const QUEUE_KEY = 'gp_lockdown_event_queue';

async function tauriInvoke<T>(cmd: string): Promise<T | null> {
  if (!IS_DESKTOP) return null;
  const { invoke } = await import('@tauri-apps/api/core');
  return invoke<T>(cmd);
}

export async function enterExamKiosk(): Promise<void> {
  try {
    if (IS_DESKTOP) {
      await tauriInvoke('exam_lockdown_enter');
    } else if (!document.fullscreenElement) {
      await document.documentElement.requestFullscreen().catch(() => undefined);
    }
  } catch (e) {
    console.warn('enterExamKiosk failed', e);
  }
}

export async function exitExamKiosk(): Promise<void> {
  try {
    if (IS_DESKTOP) {
      await tauriInvoke('exam_lockdown_exit');
    } else if (document.fullscreenElement) {
      await document.exitFullscreen().catch(() => undefined);
    }
  } catch (e) {
    console.warn('exitExamKiosk failed', e);
  }
}

type QueuedEvent = { event_type: LockdownEventType; detail?: string; client_time: string; duration_ms?: number };

function readQueue(): QueuedEvent[] {
  try {
    return JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]') as QueuedEvent[];
  } catch {
    return [];
  }
}

function writeQueue(q: QueuedEvent[]) {
  try {
    localStorage.setItem(QUEUE_KEY, JSON.stringify(q.slice(-50)));
  } catch {
    // ignore
  }
}

/** Sends queued events; events that fail (e.g. offline) stay queued for the next flush. */
async function flushQueue() {
  const q = readQueue();
  if (!q.length) return;
  const remaining: QueuedEvent[] = [];
  for (const ev of q) {
    try {
      await studentApi.reportSecurityEvent(ev);
    } catch (err) {
      const msg = err instanceof Error ? err.message : '';
      // Drop events the server rejects for good (exam closed etc.); keep network failures.
      if (/failed to fetch|network|load failed/i.test(msg)) remaining.push(ev);
    }
  }
  writeQueue(remaining);
}

export function reportLockdownEvent(event_type: LockdownEventType, detail?: string, duration_ms?: number) {
  writeQueue([...readQueue(), { event_type, detail, client_time: new Date().toISOString(), duration_ms }]);
  void flushQueue();
}

const BLOCKED_CTRL_KEYS = new Set(['c', 'v', 'x', 'a', 'p', 's', 'r', 'w', 'n', 't', 'f', 'g', 'h', 'j', 'u', 'o', 'l', 'd', 'k']);
const BLOCKED_FN_KEYS = new Set(['F1', 'F3', 'F5', 'F6', 'F7', 'F11', 'F12', 'BrowserBack', 'BrowserForward', 'BrowserRefresh']);

function isBlockedShortcut(e: KeyboardEvent): string | null {
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  if (BLOCKED_FN_KEYS.has(e.key)) return e.key;
  if ((e.ctrlKey || e.metaKey) && (BLOCKED_CTRL_KEYS.has(key) || e.shiftKey)) {
    return `${e.ctrlKey ? 'Ctrl' : 'Meta'}${e.shiftKey ? '+Shift' : ''}+${e.key}`;
  }
  if (e.altKey && (key === 'ArrowLeft' || key === 'ArrowRight' || key === 'Home' || key === 'F4')) {
    return `Alt+${e.key}`;
  }
  return null;
}

/**
 * Activates exam lockdown while `active` is true. Fully reversed on deactivate/unmount.
 */
export function useExamLockdown(active: boolean) {
  const blurStartedRef = useRef<number | null>(null);

  useEffect(() => {
    if (!active) return;
    let disposed = false;
    const unlisteners: Array<() => void> = [];

    void enterExamKiosk();
    void flushQueue();

    const onFocusLost = () => {
      if (blurStartedRef.current == null) blurStartedRef.current = Date.now();
    };
    const onFocusBack = () => {
      if (blurStartedRef.current != null) {
        const dur = Date.now() - blurStartedRef.current;
        blurStartedRef.current = null;
        if (dur > 300) reportLockdownEvent('focus_lost', 'Window focus lost', dur);
        if (IS_DESKTOP) void enterExamKiosk();
      }
    };
    const onVisibility = () => {
      if (document.hidden) {
        reportLockdownEvent('minimized', 'Exam window hidden');
        onFocusLost();
      } else {
        onFocusBack();
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      const combo = isBlockedShortcut(e);
      if (combo) {
        e.preventDefault();
        e.stopPropagation();
        reportLockdownEvent('shortcut_blocked', combo);
      }
    };
    const onClipboard = (e: ClipboardEvent) => {
      e.preventDefault();
      reportLockdownEvent('clipboard_blocked', e.type);
    };
    const blockEvent = (e: Event) => e.preventDefault();
    const onFullscreenChange = () => {
      if (!IS_DESKTOP && !document.fullscreenElement) reportLockdownEvent('fullscreen_exit', 'Browser full-screen exited');
    };
    const onOnline = () => void flushQueue();

    window.addEventListener('blur', onFocusLost);
    window.addEventListener('focus', onFocusBack);
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('keydown', onKeyDown, true);
    document.addEventListener('copy', onClipboard, true);
    document.addEventListener('cut', onClipboard, true);
    document.addEventListener('paste', onClipboard, true);
    document.addEventListener('contextmenu', blockEvent, true);
    document.addEventListener('dragstart', blockEvent, true);
    document.addEventListener('drop', blockEvent, true);
    document.addEventListener('selectstart', blockEvent, true);
    document.addEventListener('fullscreenchange', onFullscreenChange);
    window.addEventListener('online', onOnline);
    document.documentElement.classList.add('gp-exam-locked');
    const retry = window.setInterval(() => void flushQueue(), 15000);

    if (IS_DESKTOP) {
      void import('@tauri-apps/api/event').then(async ({ listen }) => {
        const map: Array<[string, () => void]> = [
          ['exam-lockdown://close-attempt', () => reportLockdownEvent('close_attempt', 'Window close requested')],
          ['exam-lockdown://minimized', () => reportLockdownEvent('minimized', 'Window minimized')],
          ['exam-lockdown://fullscreen-exit', () => {
            reportLockdownEvent('fullscreen_exit', 'Window left full-screen');
            void enterExamKiosk();
          }],
          ['exam-lockdown://focus-lost', onFocusLost],
          ['exam-lockdown://focus-regained', onFocusBack],
          ['exam-lockdown://navigation-blocked', () => reportLockdownEvent('navigation_blocked', 'External navigation blocked')],
        ];
        for (const [name, fn] of map) {
          const un = await listen(name, fn);
          if (disposed) un();
          else unlisteners.push(un);
        }
      });
    }

    return () => {
      disposed = true;
      window.clearInterval(retry);
      window.removeEventListener('blur', onFocusLost);
      window.removeEventListener('focus', onFocusBack);
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('keydown', onKeyDown, true);
      document.removeEventListener('copy', onClipboard, true);
      document.removeEventListener('cut', onClipboard, true);
      document.removeEventListener('paste', onClipboard, true);
      document.removeEventListener('contextmenu', blockEvent, true);
      document.removeEventListener('dragstart', blockEvent, true);
      document.removeEventListener('drop', blockEvent, true);
      document.removeEventListener('selectstart', blockEvent, true);
      document.removeEventListener('fullscreenchange', onFullscreenChange);
      window.removeEventListener('online', onOnline);
      document.documentElement.classList.remove('gp-exam-locked');
      unlisteners.forEach((u) => u());
      void exitExamKiosk();
    };
  }, [active]);
}
