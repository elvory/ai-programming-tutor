import { bufferKey, draftKey } from "./storage";
import type { Language } from "./types";

interface Buffer {
  key: string;
  code: string;
  // null = known absent. undefined = a denied read, never permission to overwrite.
  base: string | null | undefined;
  changed: boolean;
  conflict: boolean;
  blocked: boolean;
}

export class DraftWorkspace {
  private readonly buffers = new Map<string, Buffer>();

  get status() {
    return {
      pending: [...this.buffers.values()].filter((item) => item.changed).length,
      conflict: this.active?.conflict ?? false,
      blocked: this.active?.blocked ?? false,
    };
  }

  private active?: Buffer;

  open(id: number, language: Language, template: string): string {
    const name = bufferKey(id, language);
    const cached = this.buffers.get(name);
    if (cached?.changed) {
      this.active = cached;
      this.inspect();
      return cached.code;
    }
    const item: Buffer = {
      key: draftKey(id, language), code: cached?.code ?? template, base: cached?.base,
      changed: false, conflict: false, blocked: false,
    };
    try {
      item.base = localStorage.getItem(item.key);
      item.code = item.base ?? template;
    } catch {
      item.blocked = true;
    }
    this.buffers.set(name, item);
    this.active = item;
    return item.code;
  }

  private check(item: Buffer, latest: string | null) {
    // Another writer can converge on the same value, including an empty draft.
    if (latest === item.code) {
      item.base = latest;
      item.changed = false;
      item.blocked = false;
    }
    item.conflict = (item.base ?? null) !== latest;
  }

  inspect(key: string | null = null) {
    const item = this.active;
    if (!item || (key !== null && key !== item.key)) return false;
    try {
      this.check(item, localStorage.getItem(item.key));
    } catch {
      item.blocked = true;
    }
    return true;
  }

  edit(code: string) {
    const item = this.active;
    if (!item) return;
    item.code = code;
    item.changed = true;
    // Recheck every write: a suspended/background tab may not have received
    // its storage event yet. Storage operations are not an atomic transaction.
    this.persist(item);
  }

  private persist(item: Buffer) {
    try {
      this.check(item, localStorage.getItem(item.key));
      if (item.conflict || !item.changed) return;
      localStorage.setItem(item.key, item.code);
      item.base = item.code;
      item.blocked = false;
      item.changed = false;
    } catch {
      item.blocked = true;
    }
  }

  resolve(keepPage: boolean, template: string): string | undefined {
    const item = this.active;
    if (!item) return;
    try {
      const current = localStorage.getItem(item.key);
      this.check(item, current);
      if (item.conflict && !confirm(keepPage
        ? "将用本页代码覆盖浏览器中此题此语言的版本。请先备份，确定继续？"
        : "将放弃本页此题此语言的代码，载入浏览器中的最新版本。请先备份，确定继续？"))
        return;
      if (keepPage) {
        // persist() reads once more after a potentially long confirmation.
        item.base = current;
        item.changed = true;
        this.persist(item);
      } else {
        item.base = localStorage.getItem(item.key);
        item.code = item.base ?? template;
        item.changed = item.conflict = item.blocked = false;
      }
      return item.code;
    } catch {
      item.blocked = true;
    }
  }

  exportBuffers(onlyChanged: boolean) {
    return Object.fromEntries([...this.buffers.entries()]
      .filter(([, item]) => !onlyChanged || item.changed)
      .map(([key, item]) => [key, item.code]));
  }

  get changed() {
    return this.active?.changed ?? false;
  }
}
