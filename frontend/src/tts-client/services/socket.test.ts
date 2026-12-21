import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type WebSocket from "ws";

type Handler = (...args: unknown[]) => void;

interface FakeSocket {
  url: string;
  handlers: Map<string, Handler>;
  close: ReturnType<typeof vi.fn>;
  emit(event: string, ...args: unknown[]): void;
}

const sockets: FakeSocket[] = [];

vi.mock("ws", () => ({
  default: vi.fn(function FakeWebSocket(url: string) {
    const socket: FakeSocket = {
      url,
      handlers: new Map(),
      close: vi.fn(),
      emit(event, ...args) {
        socket.handlers.get(event)?.(...args);
      },
    };
    sockets.push(socket);
    return {
      on: (event: string, handler: Handler) => socket.handlers.set(event, handler),
      close: socket.close,
      removeAllListeners: vi.fn(),
    };
  }),
}));

import { SocketManager } from "./socket";

class TestSocket extends SocketManager {
  opened = 0;
  closed = 0;
  protected _onOpen(): void {
    this.opened += 1;
  }
  protected _onMessage(_data: WebSocket.Data): void {}
  protected _onClose(): void {
    this.closed += 1;
  }
}

const V4 = "ws://127.0.0.1:57575/Messages";
const V6 = "ws://[::1]:57575/Messages";
const last = () => sockets[sockets.length - 1];
/** The server refuses the connection: `ws` reports an error and then closes. */
const refuse = (socket: FakeSocket) => {
  socket.emit("error", new Error("ECONNREFUSED"));
  socket.emit("close");
};

describe("SocketManager", () => {
  beforeEach(() => {
    sockets.length = 0;
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("falls through to the IPv6 loopback at once when IPv4 refuses", () => {
    const manager = new TestSocket([V4, V6]);
    expect(last().url).toBe(V4);

    refuse(last());
    vi.advanceTimersByTime(0);
    expect(sockets).toHaveLength(2);
    expect(last().url).toBe(V6);

    last().emit("open");
    expect(manager.opened).toBe(1);
  });

  it("waits five seconds after every address has refused, then starts over", () => {
    new TestSocket([V4, V6]);
    refuse(last());
    vi.advanceTimersByTime(0);
    refuse(last());

    vi.advanceTimersByTime(4999);
    expect(sockets).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(sockets).toHaveLength(3);
    expect(last().url).toBe(V4);
  });

  it("reconnects to the address that worked after the connection drops", () => {
    new TestSocket([V4, V6]);
    refuse(last());
    vi.advanceTimersByTime(0);
    last().emit("open");

    last().emit("close"); // the game closed
    expect(sockets).toHaveLength(2);
    vi.advanceTimersByTime(5000);
    expect(sockets).toHaveLength(3);
    expect(last().url).toBe(V6);
  });

  it("keeps a single connection attempt alive at a time", () => {
    const manager = new TestSocket([V4, V6]);
    manager.connect();
    manager.connect();
    expect(sockets).toHaveLength(1);
  });

  it("stops trying once disconnected on purpose", () => {
    const manager = new TestSocket([V4, V6]);
    refuse(last());
    manager.disconnect();
    vi.advanceTimersByTime(60_000);
    expect(sockets).toHaveLength(1);
  });

  it("still accepts a single address", () => {
    new TestSocket(V4);
    refuse(last());
    vi.advanceTimersByTime(5000);
    expect(sockets).toHaveLength(2);
    expect(last().url).toBe(V4);
  });
});
