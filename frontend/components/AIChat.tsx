"use client";

import { useEffect, useRef, useState } from "react";
import { Alert, Button, Card, Empty, Input, Space, Spin } from "antd";
import { api, getToken, type ChatMessage, type ChatResource } from "@/lib/api";
import { t } from "@/locales/zh-CN";

export default function AIChat() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [resources, setResources] = useState<ChatResource[]>([]);
  const [videoUrls, setVideoUrls] = useState<Record<string, string>>({});
  const request = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [messages, busy, error]);

  async function send(retry = false) {
    if (request.current || (!retry && !draft.trim())) return;
    const history: ChatMessage[] = retry
      ? messages
      : [...messages, { role: "user", content: draft.trim() }];
    const controller = new AbortController();
    request.current = controller;
    setMessages(history);
    if (!retry) setDraft("");
    setBusy(true);
    setError("");
    try {
      // Keep complete recent turns within the backend's message limit.
      const result = await api.chat(history.slice(-29), controller.signal);
      if (!controller.signal.aborted) {
        setMessages([...history, { role: "assistant", content: result.info.content }]);
        setResources(result.info.resources || []);
      }
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(err instanceof Error ? err.message : t("ai.failed"));
      }
    } finally {
      if (!controller.signal.aborted) {
        request.current = null;
        setBusy(false);
      }
    }
  }

  useEffect(() => {
    let disposed = false;
    const urls: string[] = [];
    void Promise.all(resources.map(async (resource) => {
      const response = await fetch(resource.url, { headers: { "X-Session-Token": getToken() } });
      if (!response.ok) throw new Error(`视频获取失败（${response.status}）`);
      const url = URL.createObjectURL(await response.blob());
      urls.push(url);
      if (!disposed) setVideoUrls((current) => ({ ...current, [resource.url]: url }));
    })).catch((err) => { if (!disposed) setError(err instanceof Error ? err.message : t("ai.failed")); });
    return () => { disposed = true; urls.forEach(URL.revokeObjectURL); };
  }, [resources]);

  return (
    <Card className="section" size="small" title={t("ai.title")}
      extra={<Button size="small" disabled={busy || !messages.length} onClick={() => {
        setMessages([]);
        setError("");
      }}>{t("ai.clear")}</Button>}>
      <div className="ai-messages" role="log" aria-label={t("ai.title")} aria-live="polite" aria-busy={busy}>
        {!messages.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t("ai.empty")} />}
        {messages.map((item, index) => (
          <div key={index} className={`ai-message ai-message-${item.role}`}>
            <div className="muted">{t(`ai.${item.role}`)}</div>
            <div className="ai-message-content">{item.content}</div>
          </div>
        ))}
        {resources.map((resource) => videoUrls[resource.url] && (
          <video key={resource.url} controls preload="metadata" className="ai-video" src={videoUrls[resource.url]} />
        ))}
        {busy && <Space><Spin size="small" /><span>{t("ai.thinking")}</span></Space>}
        <div ref={bottom} />
      </div>
      {error && <Alert type="error" showIcon message={error} style={{ marginBottom: 12 }}
        action={<Button size="small" onClick={() => send(true)} disabled={busy}>{t("ai.retry")}</Button>} />}
      <Input.TextArea value={draft} onChange={(event) => setDraft(event.target.value)}
        aria-label={t("ai.inputLabel")} placeholder={t("ai.placeholder")} maxLength={16000}
        autoSize={{ minRows: 3, maxRows: 8 }} disabled={busy}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
            event.preventDefault();
            void send();
          }
        }} />
      <Button type="primary" loading={busy} disabled={!draft.trim()} onClick={() => send()} style={{ marginTop: 12 }}>
        {t("ai.send")}
      </Button>
    </Card>
  );
}
