import z from "zod";

const viteEnv =
  typeof import.meta !== "undefined" && typeof import.meta.env !== "undefined"
    ? import.meta.env
    : undefined;

const nodeEnv = typeof process !== "undefined" && process.env ? process.env : undefined;

// this will get whichever environment is present in the current code. Resolves nodeEnv in main process, and viteEnv in renderer.
const currentEnv =
  viteEnv && Object.keys(viteEnv).some((key) => key.startsWith("VITE_")) ? viteEnv : nodeEnv;

/** Address of the speech server that runs on this computer (svc/local-tts). */
export const DEFAULT_BACKEND_URL = "http://127.0.0.1:57576";

export const Environment = z.object({
  VITE_BACKEND_URL: z.string().default(DEFAULT_BACKEND_URL),
  VITE_DEBUG: z
    .string()
    .default("false")
    .transform((value) => value === "true"),
});

export type Environment = z.infer<typeof Environment>;

export const env = Environment.parse(currentEnv ?? {});
