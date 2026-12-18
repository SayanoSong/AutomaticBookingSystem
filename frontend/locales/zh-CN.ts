import messages from './zh-CN.yaml';
export const zhCN = messages;
export function t(key: string, values: Record<string, string | number> = {}): string {
  const value = key.split('.').reduce<unknown>((current, part) => current && typeof current === 'object' ? (current as Record<string, unknown>)[part] : undefined, zhCN)
  return typeof value === 'string'
    ? value.replace(/\{(\w+)\}/g, (placeholder, name: string) =>
        Object.prototype.hasOwnProperty.call(values, name) ? String(values[name]) : placeholder)
    : key
}
