// The X6h entry of timiniprint/data/printer_models.json, and how
// timiniprint/printing/job.py turns it and the print settings into job parameters.
import type { JobParameters } from './job';

export interface PrinterProfile {
  model: string;
  /** Printable width in dots. */
  width: number;
  dpi: number;
  textSpeed: number;
  imageSpeed: number;
  textEnergy: number;
  imageEnergy: number;
  /** RLE lines when they are no longer than raw ones. */
  compress: boolean;
  lsbFirst: boolean;
  newFormat: boolean;
  /** Bytes per BLE write. */
  chunkSize: number;
  /** Pause after each write. */
  chunkIntervalMs: number;
}

export const X6H: PrinterProfile = {
  model: 'X6h',
  width: 384,
  dpi: 200,
  textSpeed: 10,
  imageSpeed: 10,
  textEnergy: 8000,
  imageEnergy: 5000,
  compress: true,
  lsbFirst: true,
  newFormat: false,
  chunkSize: 180,
  chunkIntervalMs: 4,
};

export interface PrintSettings {
  /** Density 1-5. */
  blackening: number;
  /** Speed value sent after the lines. */
  feedPadding: number;
  /** Overrides the profile speed, text and image alike. */
  printSpeed?: number;
  /** Overrides the profile energy, text and image alike. */
  energy?: number;
}

/** The CLI defaults. */
export const DEFAULT_SETTINGS: PrintSettings = { blackening: 3, feedPadding: 0 };

/** Calibrated on the X6h: 3.4 s per ticket instead of 8 s. Below ~2000 energy nothing shows. */
export const CALIBRATED_SETTINGS: PrintSettings = { blackening: 5, feedPadding: 0, printSpeed: 1, energy: 3000 };

export function jobParameters(profile: PrinterProfile, settings: PrintSettings, isText: boolean): JobParameters {
  return {
    isText,
    speed: settings.printSpeed ?? (isText ? profile.textSpeed : profile.imageSpeed),
    energy: settings.energy ?? (isText ? profile.textEnergy : profile.imageEnergy),
    blackening: settings.blackening,
    compress: profile.compress,
    lsbFirst: profile.lsbFirst,
    newFormat: profile.newFormat,
    feedPadding: settings.feedPadding,
    dpi: profile.dpi,
  };
}
