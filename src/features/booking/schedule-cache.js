export function createScheduleCache() {
  const entries = new Map();
  const ttl = 30_000;
  return {
    recent(key) {
      const entry = entries.get(key);
      return entry && Date.now() < entry.expires ? entry.data : null;
    },
    load(key, fetchSchedule) {
      for (const [id, entry] of entries) {
        if (!entry.pending && entry.expires <= Date.now()) entries.delete(id);
      }
      const entry = entries.get(key) || { expires: 0 };
      if (entry.pending) return entry.pending;
      entries.set(key, entry);
      entry.pending = fetchSchedule().then(data => {
        entry.data = data;
        entry.expires = Date.now() + ttl;
        return data;
      }).finally(() => { entry.pending = null; });
      return entry.pending;
    },
    invalidate() { entries.clear(); },
  };
}
