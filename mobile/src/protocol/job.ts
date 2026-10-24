// Port of timiniprint/protocol/job.py: the packets of one print job.
import { concatBytes } from './bytes';
import { blackeningCmd, devStateCmd, energyCmd, feedPaperCmd, paperCmd, printModeCmd } from './commands';
import { iterLinePackets } from './encoding';

/** Row-major 1-bit image, one byte per pixel: 1 = black. */
export interface Raster {
  width: number;
  pixels: Uint8Array;
}

export interface JobParameters {
  isText: boolean;
  speed: number;
  energy: number;
  blackening: number;
  compress: boolean;
  lsbFirst: boolean;
  newFormat: boolean;
  feedPadding: number;
  dpi: number;
}

const LINE_FEED_EVERY = 200;

export function* iterJob(raster: Raster, params: JobParameters): Generator<Uint8Array> {
  const { newFormat } = params;
  yield blackeningCmd(params.blackening, newFormat);
  const energy = energyCmd(params.energy, newFormat);
  if (energy.length > 0) {
    yield energy;
  }
  yield printModeCmd(params.isText, newFormat);
  yield feedPaperCmd(params.speed, newFormat);
  yield* iterLinePackets(
    raster.pixels,
    raster.width,
    params.speed,
    params.compress,
    params.lsbFirst,
    newFormat,
    LINE_FEED_EVERY,
  );
  yield feedPaperCmd(params.feedPadding, newFormat);
  yield paperCmd(params.dpi, newFormat);
  yield paperCmd(params.dpi, newFormat);
  yield feedPaperCmd(params.feedPadding, newFormat);
  yield devStateCmd(newFormat);
}

export function buildJob(raster: Raster, params: JobParameters): Uint8Array {
  return concatBytes(iterJob(raster, params));
}
