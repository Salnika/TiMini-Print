// The X6h over Bluetooth LE, as timiniprint/transport/bluetooth/adapters/bleak_adapter.py drives
// it: writes without response on AE01, printer messages (pause/resume, end of job) on AE02.
import { PermissionsAndroid, Platform } from 'react-native';
import { BleError, BleErrorCode, BleManager, State, type Device, type Subscription } from 'react-native-ble-plx';

import { PrinterMessageParser, fromBase64, toBase64, type PrinterMessage } from '../protocol';
import type { PrinterLink } from './send';

const SERVICE_UUID = '0000ae30-0000-1000-8000-00805f9b34fb';
const WRITE_UUID = '0000ae01-0000-1000-8000-00805f9b34fb';
const NOTIFY_UUID = '0000ae02-0000-1000-8000-00805f9b34fb';
const CONNECT_TIMEOUT_MS = 8_000;
const STATE_TIMEOUT_MS = 3_000;
/** ATT header bytes in each write. */
const ATT_OVERHEAD = 3;
const MIN_WRITE_LENGTH = 20;

export interface SavedPrinter {
  id: string;
  name: string;
}

export interface FoundPrinter extends SavedPrinter {
  rssi: number | null;
}

let manager: BleManager | null = null;

/** Created on first use: on iOS, that is when the Bluetooth permission prompt shows. */
function bleManager(): BleManager {
  manager ??= new BleManager();
  return manager;
}

export function isX6h(name: string): boolean {
  return /^x6h/i.test(name);
}

const STATE_MESSAGES: Partial<Record<State, string>> = {
  [State.PoweredOff]: 'Active le Bluetooth pour imprimer.',
  [State.Unauthorized]: 'Autorise TiMini à utiliser le Bluetooth : Réglages > TiMini.',
  [State.Unsupported]: "Pas de Bluetooth sur cet appareil (le simulateur iOS n'en a pas).",
};

/** Throws a readable error unless Bluetooth is on and allowed. */
export async function requireBluetooth(): Promise<void> {
  await requestAndroidPermissions();
  const state = await settledState();
  if (state !== State.PoweredOn) {
    throw new Error(STATE_MESSAGES[state] ?? "Le Bluetooth n'est pas prêt, réessaie.");
  }
}

/** The adapter state once it left Unknown/Resetting, or after a short wait. */
async function settledState(): Promise<State> {
  const ble = bleManager();
  const state = await ble.state();
  if (state !== State.Unknown && state !== State.Resetting) {
    return state;
  }
  return new Promise((resolve) => {
    let subscription: Subscription | null = null;
    const finish = (settled: State) => {
      clearTimeout(timer);
      subscription?.remove();
      resolve(settled);
    };
    const timer = setTimeout(() => finish(State.Unknown), STATE_TIMEOUT_MS);
    subscription = ble.onStateChange((next) => {
      if (next !== State.Unknown && next !== State.Resetting) {
        finish(next);
      }
    }, true);
  });
}

async function requestAndroidPermissions(): Promise<void> {
  if (Platform.OS !== 'android') {
    return;
  }
  const permissions =
    Number(Platform.Version) >= 31
      ? [PermissionsAndroid.PERMISSIONS.BLUETOOTH_SCAN, PermissionsAndroid.PERMISSIONS.BLUETOOTH_CONNECT]
      : [PermissionsAndroid.PERMISSIONS.ACCESS_FINE_LOCATION];
  const results = await PermissionsAndroid.requestMultiple(permissions);
  if (Object.values(results).some((result) => result !== PermissionsAndroid.RESULTS.GRANTED)) {
    throw new Error('TiMini a besoin de la permission Bluetooth pour imprimer.');
  }
}

/** Reports every named device nearby until the returned function is called. */
export function scanPrinters(onFound: (printer: FoundPrinter) => void, onError: (error: Error) => void): () => void {
  const ble = bleManager();
  let stopped = false;
  requireBluetooth()
    .then(() => {
      if (stopped) {
        return;
      }
      return ble.startDeviceScan(null, { allowDuplicates: false }, (error, device) => {
        if (error) {
          onError(new Error(describeBleError(error)));
          return;
        }
        const name = device?.name ?? device?.localName;
        if (device && name) {
          onFound({ id: device.id, name, rssi: device.rssi });
        }
      });
    })
    .catch(onError);
  return () => {
    stopped = true;
    ble.stopDeviceScan().catch(() => undefined);
  };
}

/** The first X6h that shows up. */
export function findPrinter(timeoutMs: number): Promise<SavedPrinter> {
  return new Promise((resolve, reject) => {
    const finish = (result: () => void) => {
      clearTimeout(timer);
      stop();
      result();
    };
    const timer = setTimeout(
      () =>
        finish(() =>
          reject(
            new Error(
              "Aucune X6h trouvée. Est-elle allumée ? Si le Mac y est connecté (démon --serve), arrête-le : elle n'accepte qu'une connexion.",
            ),
          ),
        ),
      timeoutMs,
    );
    const stop = scanPrinters(
      (printer) => {
        if (isX6h(printer.name)) {
          finish(() => resolve({ id: printer.id, name: printer.name }));
        }
      },
      (error) => finish(() => reject(error)),
    );
  });
}

export class BlePrinterLink implements PrinterLink {
  private readonly parser = new PrinterMessageParser();
  private readonly listeners = new Set<(message: PrinterMessage) => void>();
  private readonly subscriptions: Subscription[] = [];
  private connected = true;

  private constructor(
    private readonly device: Device,
    readonly maxWriteLength: number,
  ) {}

  static async connect(id: string, onDisconnected: (link: BlePrinterLink) => void): Promise<BlePrinterLink> {
    const ble = bleManager();
    const device = await (await ble.connectToDevice(id, { timeout: CONNECT_TIMEOUT_MS })).discoverAllServicesAndCharacteristics();
    const link = new BlePrinterLink(device, Math.max(MIN_WRITE_LENGTH, device.mtu - ATT_OVERHEAD));
    link.subscriptions.push(
      device.monitorCharacteristicForService(SERVICE_UUID, NOTIFY_UUID, (error, characteristic) => {
        if (!error && characteristic?.value) {
          link.receive(fromBase64(characteristic.value));
        }
      }),
      ble.onDeviceDisconnected(id, () => {
        link.close();
        onDisconnected(link);
      }),
    );
    return link;
  }

  get isConnected(): boolean {
    return this.connected;
  }

  async write(chunk: Uint8Array): Promise<void> {
    if (!this.connected) {
      throw new Error("La connexion à l'imprimante a été perdue.");
    }
    await this.device.writeCharacteristicWithoutResponseForService(SERVICE_UUID, WRITE_UUID, toBase64(chunk));
  }

  subscribe(listener: (message: PrinterMessage) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  async disconnect(): Promise<void> {
    const wasConnected = this.connected;
    this.close();
    if (wasConnected) {
      await bleManager()
        .cancelDeviceConnection(this.device.id)
        .catch(() => undefined);
    }
  }

  private receive(data: Uint8Array): void {
    for (const message of this.parser.feed(data)) {
      for (const listener of this.listeners) {
        listener(message);
      }
    }
  }

  private close(): void {
    this.connected = false;
    for (const subscription of this.subscriptions.splice(0)) {
      subscription.remove();
    }
  }
}

/** A sentence for the user, for Bluetooth errors and others alike. */
export function describeBleError(error: unknown): string {
  if (error instanceof BleError) {
    switch (error.errorCode) {
      case BleErrorCode.BluetoothPoweredOff:
        return STATE_MESSAGES[State.PoweredOff] as string;
      case BleErrorCode.BluetoothUnauthorized:
        return STATE_MESSAGES[State.Unauthorized] as string;
      case BleErrorCode.BluetoothUnsupported:
        return STATE_MESSAGES[State.Unsupported] as string;
      case BleErrorCode.DeviceConnectionFailed:
      case BleErrorCode.DeviceNotFound:
      case BleErrorCode.OperationTimedOut:
        return "Impossible de se connecter à l'imprimante : est-elle allumée et à portée ?";
      case BleErrorCode.DeviceDisconnected:
      case BleErrorCode.DeviceNotConnected:
        return "La connexion à l'imprimante a été perdue.";
    }
    return error.reason ?? error.message;
  }
  return error instanceof Error ? error.message : String(error);
}
