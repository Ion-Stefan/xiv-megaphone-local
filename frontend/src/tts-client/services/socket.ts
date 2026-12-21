import WebSocket from "ws";

/** Pause before trying again once every address has refused, or after a connection dropped. */
const RETRY_MS = 5000;

export abstract class SocketManager {
  private ws: WebSocket | null = null;
  private retryTimer: NodeJS.Timeout | null = null;
  private connected = false;
  private destroyed = false;
  /** Which of `urls` the next attempt uses. Stays on the one that last worked. */
  private next = 0;
  /** Attempts since the last pause; a full round of refusals earns a pause. */
  private tried = 0;
  protected readonly urls: string[];
  protected onOpen: (() => void) | null = null;
  protected onClose: (() => void) | null = null;

  /**
   * `urls` are alternative addresses of the same server, tried one after the
   * other. The game plugin listens on a single loopback address, and which one
   * (127.0.0.1 or ::1) depends on how the plugin resolves "localhost".
   */
  constructor(urls: string | string[]) {
    this.urls = Array.isArray(urls) ? urls : [urls];
    this.connect();
  }

  /** The address of the current (or next) connection. */
  protected get url(): string {
    return this.urls[this.next];
  }

  connect() {
    if (this.destroyed) return;
    if (this.ws) return;
    const url = this.url;
    this.ws = new WebSocket(url);
    this.ws.on("open", () => {
      this.connected = true;
      this.tried = 0;
      console.log(`Connected to WebSocket at ${url}`);
      this.clearRetry();
      this._onOpen();
      if (this.onOpen) this.onOpen();
    });
    this.ws.on("message", (data) => {
      this._onMessage(data);
    });
    this.ws.on("close", () => {
      const wasConnected = this.connected;
      if (wasConnected) {
        console.log(`Disconnected from WebSocket at ${url}`);
      }
      this.connected = false;
      this._onClose();
      this.ws = null;
      if (this.onClose) this.onClose();
      if (this.destroyed) return;

      if (wasConnected) {
        // Same address first when the server comes back.
        this.tried = 0;
        this.retry(RETRY_MS);
        return;
      }
      // Refused: move on to the next address at once; pause after a full round.
      this.next = (this.next + 1) % this.urls.length;
      this.tried += 1;
      if (this.tried >= this.urls.length) {
        this.tried = 0;
        this.retry(RETRY_MS);
      } else {
        this.retry(0);
      }
    });
    this.ws.on("error", () => {
      // Reconnection is scheduled by the close handler.
    });
  }

  disconnect() {
    this.destroyed = true;
    this.clearRetry();
    if (this.ws) {
      this.ws.removeAllListeners();
      this.ws.close();
      this.ws = null;
    }
  }

  protected abstract _onOpen(): void;
  protected abstract _onMessage(data: WebSocket.Data): void;
  protected abstract _onClose(): void;

  private clearRetry() {
    if (this.retryTimer) {
      clearTimeout(this.retryTimer);
      this.retryTimer = null;
    }
  }

  private retry(delayMs: number) {
    this.clearRetry();
    this.retryTimer = setTimeout(() => {
      this.retryTimer = null;
      this.connect();
    }, delayMs);
  }
}
