import { contextBridge, ipcRenderer } from "electron";

contextBridge.exposeInMainWorld("voicer", {
  audioRpc: (cmd: string, args: Record<string, unknown> = {}) => ipcRenderer.invoke("voicer:audioRpc", cmd, args),
  getHealth: () => ipcRenderer.invoke("voicer:health"),
  workerRequest: (endpoint: string, method = "GET", body?: unknown) =>
    ipcRenderer.invoke("voicer:workerRequest", endpoint, method, body),
  pickAudioFile: () => ipcRenderer.invoke("voicer:pickAudioFile"),
  pickExportFile: (format: "wav" | "mp3", defaultName?: string) =>
    ipcRenderer.invoke("voicer:pickExportFile", format, defaultName),
  getWorkspacePaths: () => ipcRenderer.invoke("voicer:getWorkspacePaths"),
});
