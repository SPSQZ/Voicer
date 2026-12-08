import { app, BrowserWindow, dialog, ipcMain } from "electron";
import { ChildProcessWithoutNullStreams, spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";

const WORKSPACE_ROOT = path.resolve(__dirname, "..", "..");
const AUDIO_EXE = path.join(WORKSPACE_ROOT, "audio-engine", "build", "Release", "voicer-audio.exe");
const WORKER_PORT = 8765;
const WORKER_BASE = `http://127.0.0.1:${WORKER_PORT}`;

let mainWindow: BrowserWindow | null = null;
let audioProc: ChildProcessWithoutNullStreams | null = null;
let workerProc: ChildProcessWithoutNullStreams | null = null;
let nextRpcId = 1;
const pendingRpc = new Map<number, { resolve: (val: unknown) => void; reject: (err: Error) => void }>();
let audioReady = false;
let audioVersion = "";

function startAudioHost(): void {
  if (audioProc || !fs.existsSync(AUDIO_EXE)) {
    return;
  }
  audioProc = spawn(AUDIO_EXE, ["--serve"], {
    cwd: WORKSPACE_ROOT,
    stdio: ["pipe", "pipe", "pipe"],
  });

  const rl = readline.createInterface({ input: audioProc.stdout });
  rl.on("line", (line) => {
    const trimmed = line.trim();
    if (!trimmed) return;
    try {
      const msg = JSON.parse(trimmed) as { id?: number; ok?: boolean; result?: unknown; error?: string };
      if (typeof msg.id === "number" && pendingRpc.has(msg.id)) {
        const entry = pendingRpc.get(msg.id)!;
        pendingRpc.delete(msg.id);
        if (msg.ok) {
          entry.resolve(msg.result);
        } else {
          entry.reject(new Error(msg.error || "Audio engine command failed"));
        }
      }
    } catch {
      // ignore non-JSON diagnostic lines
    }
  });

  audioProc.on("exit", () => {
    audioReady = false;
    audioProc = null;
    for (const [id, entry] of pendingRpc.entries()) {
      entry.reject(new Error("Audio engine exited"));
      pendingRpc.delete(id);
    }
  });

  audioRpc("ping", {})
    .then((res) => {
      const data = res as { status?: string; rubberbandVersion?: string };
      audioReady = data?.status === "ready";
      audioVersion = data?.rubberbandVersion || "";
    })
    .catch(() => {
      audioReady = false;
    });
}

function startWorker(): void {
  if (workerProc) return;
  const workerDir = path.join(WORKSPACE_ROOT, "worker");
  const venvPython = path.join(
    workerDir,
    process.platform === "win32" ? ".venv\\Scripts\\python.exe" : ".venv/bin/python"
  );
  const uvArgs = [
    "-u",
    "-m",
    "uvicorn",
    "src.server:create_app",
    "--factory",
    "--app-dir",
    workerDir,
    "--host",
    "127.0.0.1",
    "--port",
    String(WORKER_PORT),
  ];

  const useVenv = fs.existsSync(venvPython);
  const cmd = useVenv ? venvPython : "uv";
  const args = useVenv ? uvArgs : ["--project", workerDir, "run", "python", ...uvArgs];

  workerProc = spawn(cmd, args, {
    cwd: workerDir,
    stdio: ["pipe", "pipe", "pipe"],
    env: {
      ...process.env,
      PYTHONUNBUFFERED: "1",
      PYTHONPATH: workerDir,
      VOICER_DATA_DIR: app.getPath("userData"),
    },
  });
  workerProc.stderr.on("data", (d) => {
    const text = d.toString().trim();
    if (text) console.error(`[voicer-worker] ${text}`);
  });
  workerProc.on("error", (err) => {
    console.error("[voicer-worker] failed to spawn:", err);
    workerProc = null;
  });
  workerProc.on("exit", () => {
    workerProc = null;
  });
}

function audioRpc(cmd: string, args: Record<string, unknown> = {}): Promise<unknown> {
  if (!audioProc) {
    startAudioHost();
  }
  if (!audioProc) {
    return Promise.reject(new Error(`Audio engine binary missing: ${AUDIO_EXE}`));
  }
  const id = nextRpcId++;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      if (pendingRpc.has(id)) {
        pendingRpc.delete(id);
        reject(new Error(`Audio RPC timeout for '${cmd}'`));
      }
    }, 15000);
    pendingRpc.set(id, {
      resolve: (val) => {
        clearTimeout(timer);
        resolve(val);
      },
      reject: (err) => {
        clearTimeout(timer);
        reject(err);
      },
    });
    audioProc!.stdin.write(JSON.stringify({ id, cmd, args }) + "\n");
  });
}

async function getEngineHealth() {
  let workerReady = false;
  let workerDevice = "";
  let activeVramSlot: string | null = null;
  let vramAllocatedMb = 0;
  let pcmPort = 0;

  try {
    const resp = await fetch(`${WORKER_BASE}/health`);
    if (resp.ok) {
      const j = (await resp.json()) as {
        status: string;
        pcm_port: number;
        vram: { device_name: string; active_slot: string | null; allocated_mb: number };
      };
      workerReady = j.status === "ok";
      workerDevice = j.vram?.device_name || "";
      activeVramSlot = j.vram?.active_slot ?? null;
      vramAllocatedMb = j.vram?.allocated_mb ?? 0;
      pcmPort = j.pcm_port ?? 0;
    }
  } catch {
    workerReady = false;
  }

  if (!audioReady && audioProc) {
    try {
      const res = (await audioRpc("ping", {})) as { status?: string; rubberbandVersion?: string };
      audioReady = res?.status === "ready";
      audioVersion = res?.rubberbandVersion || "";
    } catch {
      audioReady = false;
    }
  }

  return {
    audioEngineReady: audioReady,
    audioVersion,
    workerReady,
    workerDevice,
    activeVramSlot,
    vramAllocatedMb,
    pcmPort,
  };
}

function createWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1360,
    height: 880,
    minWidth: 1080,
    minHeight: 720,
    backgroundColor: "#0b0f19",
    title: "Voicer Studio",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  if (process.env.VITE_DEV_SERVER_URL || !app.isPackaged) {
    const devUrl = process.env.VITE_DEV_SERVER_URL || "http://127.0.0.1:5173";
    mainWindow.loadURL(devUrl).catch(() => {
      mainWindow?.loadFile(path.join(__dirname, "..", "dist", "index.html"));
    });
  } else {
    mainWindow.loadFile(path.join(__dirname, "..", "dist", "index.html"));
  }
}

app.whenReady().then(() => {
  startAudioHost();
  startWorker();

  ipcMain.handle("voicer:audioRpc", (_ev, cmd: string, args: Record<string, unknown>) => audioRpc(cmd, args));
  ipcMain.handle("voicer:health", () => getEngineHealth());
  ipcMain.handle("voicer:workerRequest", async (_ev, endpoint: string, method: string, body?: unknown) => {
    const resp = await fetch(`${WORKER_BASE}${endpoint}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error((data as { detail?: string }).detail || `Worker error ${resp.status}`);
    }
    return data;
  });
  ipcMain.handle("voicer:pickAudioFile", async () => {
    const res = await dialog.showOpenDialog({
      properties: ["openFile"],
      filters: [{ name: "Audio Files", extensions: ["wav", "mp3", "flac"] }],
    });
    return res.canceled ? null : res.filePaths[0];
  });
  ipcMain.handle("voicer:pickExportFile", async (_ev, format: "wav" | "mp3", defaultName?: string) => {
    const res = await dialog.showSaveDialog({
      defaultPath: defaultName || `voicer_output.${format}`,
      filters: [{ name: format.toUpperCase(), extensions: [format] }],
    });
    return res.canceled ? null : res.filePath;
  });
  ipcMain.handle("voicer:getWorkspacePaths", () => {
    const userDataDir = app.getPath("userData");
    const scratchDir = path.join(userDataDir, "scratch");
    const takesDir = path.join(userDataDir, "takes");
    fs.mkdirSync(scratchDir, { recursive: true });
    fs.mkdirSync(takesDir, { recursive: true });
    return {
      workspaceRoot: WORKSPACE_ROOT,
      userDataDir,
      takesDir,
      tempOutputDir: scratchDir,
    };
  });

  createWindow();
});

function killChildTree(proc: ChildProcessWithoutNullStreams | null): void {
  if (!proc) return;
  try {
    if (process.platform === "win32" && proc.pid) {
      spawn("taskkill", ["/pid", String(proc.pid), "/T", "/F"], { stdio: "ignore", windowsHide: true });
    } else {
      proc.kill();
    }
  } catch {
    // ignore
  }
}

app.on("before-quit", () => {
  if (audioProc) {
    try {
      audioProc.stdin.write(JSON.stringify({ id: 999999, cmd: "shutdown" }) + "\n");
    } catch {
      // ignore
    }
    killChildTree(audioProc);
  }
  killChildTree(workerProc);
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
