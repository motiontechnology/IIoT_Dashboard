import { useEffect, useState } from 'react';
import type {
  ActiveAlarm,
  IndustrialAsset,
  TelemetryDataPoint,
  TelemetryPayload,
} from '../types/telemetry';

const MAX_WINDOW_SIZE = 30;
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
const WEBSOCKET_BASE_URL = import.meta.env.VITE_WS_BASE_URL || 'ws://localhost:8000';

export const INITIAL_ASSETS: IndustrialAsset[] = [
  {
    id: 'vfd-veikong-01',
    name: 'Main Conveyor Drive',
    model: 'Veikong VFD500',
    protocol: 'Modbus TCP',
    unsTopic: 'motiontech/monterrey/line1/vfd01',
    status: 'ONLINE',
    ratedCurrentA: 18.5,
  },
  {
    id: 'plc-s7-1200',
    name: 'Packaging Cell Controller',
    model: 'Siemens S7-1214C',
    protocol: 'S7 Protocol',
    unsTopic: 'motiontech/monterrey/line1/plc01',
    status: 'ONLINE',
    ratedCurrentA: 12.0,
  },
  {
    id: 'vfd-veikong-02',
    name: 'Exhaust Blower VFD',
    model: 'Veikong VFD500-M',
    protocol: 'Modbus TCP',
    unsTopic: 'motiontech/monterrey/hvac/vfd02',
    status: 'ONLINE',
    ratedCurrentA: 24.0,
  },
];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isTelemetryPayload(value: unknown): value is TelemetryPayload {
  if (
    !isRecord(value)
    || typeof value.asset_id !== 'string'
    || typeof value.timestamp !== 'string'
    || Number.isNaN(Date.parse(value.timestamp))
  ) {
    return false;
  }

  const metricKeys = ['frequencyHz', 'currentA', 'busVoltageV', 'temperatureC', 'rpm'] as const;
  return metricKeys.every((key) => {
    const metric = value[key];
    return typeof metric === 'number' && Number.isFinite(metric);
  });
}

function toDataPoint(payload: TelemetryPayload): TelemetryDataPoint {
  return {
    timestamp: new Date(payload.timestamp).toTimeString().split(' ')[0] ?? payload.timestamp,
    frequencyHz: payload.frequencyHz,
    currentA: payload.currentA,
    busVoltageV: payload.busVoltageV,
    temperatureC: payload.temperatureC,
    rpm: payload.rpm,
  };
}

function mergeHistory(
  fetchedPoints: TelemetryDataPoint[],
  livePoints: TelemetryDataPoint[],
): TelemetryDataPoint[] {
  const pointsByTimestamp = new Map<string, TelemetryDataPoint>();
  for (const point of [...fetchedPoints, ...livePoints]) {
    pointsByTimestamp.set(point.timestamp, point);
  }
  return [...pointsByTimestamp.values()].slice(-MAX_WINDOW_SIZE);
}

export function useTelemetryStream(selectedAsset: IndustrialAsset) {
  const [isStreaming, setIsStreaming] = useState<boolean>(true);
  const [history, setHistory] = useState<TelemetryDataPoint[]>([]);
  const [alarms, setAlarms] = useState<ActiveAlarm[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    setHistory([]);

    async function loadHistory(): Promise<void> {
      try {
        const assetId = encodeURIComponent(selectedAsset.id);
        const response = await fetch(
          `${API_BASE_URL}/api/v1/assets/${assetId}/history?limit=${MAX_WINDOW_SIZE}`,
          { signal: controller.signal },
        );
        if (!response.ok) {
          throw new Error(`History request failed with status ${response.status}`);
        }

        const data: unknown = await response.json();
        if (!Array.isArray(data) || !data.every(isTelemetryPayload)) {
          throw new Error('History response did not contain valid telemetry payloads');
        }
        if (data.some((payload) => payload.asset_id !== selectedAsset.id)) {
          throw new Error(`History response contained data for a different asset`);
        }

        const fetchedPoints = data.map(toDataPoint);
        setHistory((livePoints) => mergeHistory(fetchedPoints, livePoints));
      } catch (error) {
        if (controller.signal.aborted) return;
        console.error(`Failed to load telemetry history for ${selectedAsset.id}`, error);
      }
    }

    void loadHistory();
    return () => controller.abort();
  }, [selectedAsset.id]);

  useEffect(() => {
    if (!isStreaming) return;

    const assetId = encodeURIComponent(selectedAsset.id);
    const socket = new WebSocket(`${WEBSOCKET_BASE_URL}/ws/telemetry/${assetId}`);

    socket.onmessage = (event: MessageEvent<string>) => {
      try {
        const data: unknown = JSON.parse(event.data);
        if (!isTelemetryPayload(data) || data.asset_id !== selectedAsset.id) {
          throw new Error('WebSocket message was not valid telemetry for the selected asset');
        }

        const point = toDataPoint(data);
        setHistory((previous) => [...previous.slice(-(MAX_WINDOW_SIZE - 1)), point]);

        if (data.currentA > selectedAsset.ratedCurrentA * 1.15) {
          setAlarms((previous) => {
            const hasUnacknowledgedAlarm = previous.some(
              (alarm) => alarm.assetId === selectedAsset.id && !alarm.acknowledged,
            );
            if (hasUnacknowledgedAlarm) return previous;

            return [
              {
                id: crypto.randomUUID(),
                assetId: selectedAsset.id,
                assetName: selectedAsset.name,
                severity: 'CRITICAL',
                message: `Overcurrent fault detected: ${data.currentA} A (Rated: ${selectedAsset.ratedCurrentA} A)`,
                timestamp: point.timestamp,
                acknowledged: false,
              },
              ...previous,
            ];
          });
        }
      } catch (error) {
        console.error(`Failed to process telemetry for ${selectedAsset.id}`, error);
      }
    };

    socket.onerror = (event: Event) => {
      console.error(`Telemetry WebSocket error for ${selectedAsset.id}`, event);
    };

    return () => socket.close();
  }, [isStreaming, selectedAsset]);

  const acknowledgeAlarm = (alarmId: string): void => {
    setAlarms((previous) =>
      previous.map((alarm) =>
        alarm.id === alarmId ? { ...alarm, acknowledged: true } : alarm,
      ),
    );
  };

  const latest: TelemetryDataPoint = history[history.length - 1] ?? {
    timestamp: '--:--:--',
    frequencyHz: 60.0,
    currentA: 0,
    busVoltageV: 540.0,
    temperatureC: 45.0,
    rpm: 1750,
  };

  return {
    latest,
    history,
    alarms,
    isStreaming,
    setIsStreaming,
    acknowledgeAlarm,
  };
}
