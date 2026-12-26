import type { WebContents } from "electron";
import type { DictionaryEntry } from "../shared/dictionary";
import type { ConnectionStatus, Preset } from "../shared/types";
import { TtsSocket } from "../tts-client/index";

type ConnectionChangeHandler = (status: ConnectionStatus) => void;

export class TtsManager {
  private socket: TtsSocket | null = null;
  private status: ConnectionStatus = "disconnected";
  private onChange: ConnectionChangeHandler;
  private webContents: WebContents | null = null;
  private dictionary: DictionaryEntry[] = [];

  constructor(onChange: ConnectionChangeHandler) {
    this.onChange = onChange;
  }

  setWebContents(wc: WebContents) {
    this.webContents = wc;
  }

  connect(opts: { port: number; preset: Preset; dictionary?: DictionaryEntry[] }) {
    if (this.status === "connected" || this.status === "connecting") return;
    // Checked before the status changes: failing here must not leave the manager
    // "connecting" forever, which would turn every later attempt into a no-op.
    if (!this.webContents) {
      throw new Error("WebContents not set. Call setWebContents first.");
    }
    // A socket that never got through keeps retrying on its own while the status
    // reads "disconnected". Retire it, or two sockets would both deliver every line.
    this.socket?.disconnect();
    this.socket = null;

    this.status = "connecting";
    this.onChange(this.status);

    if (opts.dictionary) this.dictionary = opts.dictionary;

    this.socket = new TtsSocket({
      port: opts.port,
      preset: opts.preset,
      dictionary: this.dictionary,
      webContents: this.webContents,
      onConnected: () => {
        this.status = "connected";
        this.onChange(this.status);
      },
      onDisconnected: () => {
        if (this.status !== "disconnected") {
          this.status = "disconnected";
          this.onChange(this.status);
        }
      },
    });
  }

  disconnect() {
    if (this.status === "disconnected") return;
    this.socket?.disconnect();
    this.socket = null;
    this.status = "disconnected";
    this.onChange(this.status);
  }

  getStatus(): ConnectionStatus {
    return this.status;
  }

  updatePreset(preset: Preset) {
    this.socket?.updatePreset(preset);
  }

  /** Kept also while there is no connection, for the next one. */
  updateDictionary(dictionary: DictionaryEntry[]) {
    this.dictionary = dictionary;
    this.socket?.updateDictionary(dictionary);
  }
}
