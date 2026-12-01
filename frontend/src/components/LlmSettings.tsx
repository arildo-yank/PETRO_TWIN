import { useEffect, useRef, useState } from "react";
import type { LlmConfig } from "../lib/api";

const providers: Record<string, string> = {
  offline: "Offline",
  openai: "OpenAI",
  claude: "Anthropic Claude",
  deepseek: "DeepSeek",
  gemini: "Google Gemini",
  openrouter: "OpenRouter",
  ollama: "Ollama (local)",
  compatible: "OpenAI-compatible",
};

export const providerLabel = (provider: string) => providers[provider] ?? "Offline";

export function LlmSettings({ currentProvider, onClose, onApply }: {
  currentProvider: string;
  onClose: () => void;
  onApply: (config?: LlmConfig) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [provider, setProvider] = useState(currentProvider);
  const [model, setModel] = useState("");
  const [key, setKey] = useState("");

  useEffect(() => { dialog.current?.showModal(); }, []);

  return (
    <dialog ref={dialog} className="llm-dialog" onCancel={onClose} aria-labelledby="llm-title">
      <form onSubmit={(event) => {
        event.preventDefault();
        onApply(provider === "offline" ? undefined : { provider, model: model.trim(), key: key.trim() });
      }}>
        <h2 id="llm-title">Copilot settings</h2>
        <label>Provider
          <select value={provider} onChange={(event) => {
            setProvider(event.target.value);
            setModel("");
            setKey("");
          }}>
            {Object.entries(providers).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </label>
        {provider !== "offline" && <>
          <label>Model ID
            <input value={model} onChange={(event) => setModel(event.target.value)}
              required maxLength={160} autoComplete="off" placeholder="Provider model identifier" />
          </label>
          <label>API key{provider === "ollama" ? " (optional)" : ""}
            <input type="password" value={key} onChange={(event) => setKey(event.target.value)}
              required={provider !== "ollama"} maxLength={4096} autoComplete="off" />
          </label>
          {provider === "compatible" && <p>The server administrator configures the compatible endpoint.</p>}
          <p>Your key stays in this tab until reload. Copilot and AI Council requests are sent to the selected provider through this app’s server.</p>
        </>}
        <div className="llm-actions">
          <button className="tab" type="button" onClick={onClose}>Cancel</button>
          <button className="tab active" type="submit">{provider === "offline" ? "Use offline mode" : "Use model"}</button>
        </div>
      </form>
    </dialog>
  );
}
