import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

const STORAGE_KEY = 'ludoradar_user_state_v1';
const AUTO_MARK_SEEN_DELAY_MS = 5000;
const MAX_SEEN_IDS = 3000;

interface PersistedBoardState {
  seenIds: string[];
  pinnedIds: string[];
  dismissedIds: string[];
}

const EMPTY_STATE: PersistedBoardState = {
  seenIds: [],
  pinnedIds: [],
  dismissedIds: [],
};

/**
 * Construit un identifiant stable pour un jeu :
 * EAN (chiffres uniquement, >= 8 caractères) en priorité, sinon titre normalisé.
 */
export function getStableGameKey(item: { ean?: string | null; title: string }): string {
  const cleanEan = (item.ean ?? '').replace(/\D+/g, '');
  if (cleanEan.length >= 8) {
    return `ean:${cleanEan}`;
  }
  const normalizedTitle = item.title
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
  return `title:${normalizedTitle || item.title.trim().toLowerCase()}`;
}

function readPersistedState(): PersistedBoardState {
  if (typeof window === 'undefined') return EMPTY_STATE;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return EMPTY_STATE;
    const parsed = JSON.parse(raw) as Partial<PersistedBoardState>;
    return {
      seenIds: Array.isArray(parsed.seenIds) ? parsed.seenIds.filter((x): x is string => typeof x === 'string') : [],
      pinnedIds: Array.isArray(parsed.pinnedIds)
        ? parsed.pinnedIds.filter((x): x is string => typeof x === 'string')
        : [],
      dismissedIds: Array.isArray(parsed.dismissedIds)
        ? parsed.dismissedIds.filter((x): x is string => typeof x === 'string')
        : [],
    };
  } catch {
    return EMPTY_STATE;
  }
}

function writePersistedState(state: PersistedBoardState): void {
  if (typeof window === 'undefined') return;
  try {
    const trimmed: PersistedBoardState = {
      seenIds: state.seenIds.slice(-MAX_SEEN_IDS),
      pinnedIds: state.pinnedIds,
      dismissedIds: state.dismissedIds,
    };
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(trimmed));
  } catch {
    // Safari navigation privée ou quota dépassé : on dégrade silencieusement
  }
}

export function useLocalBoardState(allItemKeys: string[]) {
  const [persisted, setPersisted] = useState<PersistedBoardState>(readPersistedState);

  // Instantané des IDs déjà connus dans localStorage avant la session courante
  // (permet de garder le badge "Nouveau" visible pendant toute la session de lecture
  // tout en enregistrant automatiquement les IDs comme vus pour la prochaine visite).
  const baselineSeenRef = useRef<Set<string>>(new Set(persisted.seenIds));
  const [sessionNewKeys, setSessionNewKeys] = useState<Set<string>>(() => new Set());

  // Met à jour la liste des nouveautés de la session lorsque les données arrivent ou se rafraîchissent
  useEffect(() => {
    if (allItemKeys.length === 0) return;
    const baseline = baselineSeenRef.current;
    const fresh = new Set<string>();
    for (const key of allItemKeys) {
      if (!baseline.has(key)) {
        fresh.add(key);
      }
    }
    setSessionNewKeys(fresh);
  }, [allItemKeys]);

  // Persiste automatiquement les IDs affichés dans `seenIds` au bout de quelques secondes
  // afin qu'ils ne soient plus marqués "Nouveau" lors de la prochaine ouverture de l'app.
  useEffect(() => {
    if (allItemKeys.length === 0) return;

    const timer = window.setTimeout(() => {
      setPersisted((prev) => {
        const seenSet = new Set(prev.seenIds);
        let changed = false;
        for (const key of allItemKeys) {
          if (!seenSet.has(key)) {
            seenSet.add(key);
            changed = true;
          }
        }
        if (!changed) return prev;
        const next: PersistedBoardState = {
          ...prev,
          seenIds: Array.from(seenSet).slice(-MAX_SEEN_IDS),
        };
        writePersistedState(next);
        return next;
      });
    }, AUTO_MARK_SEEN_DELAY_MS);

    return () => window.clearTimeout(timer);
  }, [allItemKeys]);

  const pinnedSet = useMemo(() => new Set(persisted.pinnedIds), [persisted.pinnedIds]);
  const dismissedSet = useMemo(() => new Set(persisted.dismissedIds), [persisted.dismissedIds]);

  const markAllSeen = useCallback(() => {
    const nextSeen = new Set(baselineSeenRef.current);
    for (const key of allItemKeys) {
      nextSeen.add(key);
    }
    baselineSeenRef.current = nextSeen;
    setSessionNewKeys(new Set());

    setPersisted((prev) => {
      const merged = new Set(prev.seenIds);
      for (const key of allItemKeys) {
        merged.add(key);
      }
      const next: PersistedBoardState = {
        ...prev,
        seenIds: Array.from(merged).slice(-MAX_SEEN_IDS),
      };
      writePersistedState(next);
      return next;
    });
  }, [allItemKeys]);

  const togglePin = useCallback((key: string) => {
    setPersisted((prev) => {
      const set = new Set(prev.pinnedIds);
      if (set.has(key)) {
        set.delete(key);
      } else {
        set.add(key);
      }
      const next: PersistedBoardState = {
        ...prev,
        pinnedIds: Array.from(set),
      };
      writePersistedState(next);
      return next;
    });
  }, []);

  const dismissItem = useCallback((key: string) => {
    setPersisted((prev) => {
      const dismissed = new Set(prev.dismissedIds);
      dismissed.add(key);
      const next: PersistedBoardState = {
        ...prev,
        dismissedIds: Array.from(dismissed),
      };
      writePersistedState(next);
      return next;
    });
  }, []);

  const restoreItem = useCallback((key: string) => {
    setPersisted((prev) => {
      if (!prev.dismissedIds.includes(key)) return prev;
      const next: PersistedBoardState = {
        ...prev,
        dismissedIds: prev.dismissedIds.filter((id) => id !== key),
      };
      writePersistedState(next);
      return next;
    });
  }, []);

  const restoreAllDismissed = useCallback(() => {
    setPersisted((prev) => {
      if (prev.dismissedIds.length === 0) return prev;
      const next: PersistedBoardState = {
        ...prev,
        dismissedIds: [],
      };
      writePersistedState(next);
      return next;
    });
  }, []);

  const isNew = useCallback((key: string) => sessionNewKeys.has(key), [sessionNewKeys]);
  const isPinned = useCallback((key: string) => pinnedSet.has(key), [pinnedSet]);
  const isDismissed = useCallback((key: string) => dismissedSet.has(key), [dismissedSet]);

  return {
    sessionNewKeys,
    pinnedSet,
    dismissedSet,
    isNew,
    isPinned,
    isDismissed,
    markAllSeen,
    togglePin,
    dismissItem,
    restoreItem,
    restoreAllDismissed,
  };
}
