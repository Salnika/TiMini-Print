import { StatusBar } from 'expo-status-bar';
import { useMemo } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { CALIBRATED_SETTINGS, X6H, iterJob, iterTransferChunks, jobParameters, type Raster } from './src/protocol';

/** A framed card with a few bars: enough to run the encoder on the phone until rendering lands. */
function sampleRaster(): Raster {
  const { width } = X6H;
  const height = 240;
  const pixels = new Uint8Array(width * height);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const frame = x < 2 || x >= width - 2 || y < 2 || y >= height - 2;
      const bar = y % 40 >= 16 && y % 40 < 24 && x >= 24 && x < 24 + ((y * 7) % 300);
      pixels[y * width + x] = frame || bar ? 1 : 0;
    }
  }
  return { width, pixels };
}

export default function App() {
  const job = useMemo(() => {
    const started = Date.now();
    const packets = Array.from(iterJob(sampleRaster(), jobParameters(X6H, CALIBRATED_SETTINGS, true)));
    const writes = Array.from(iterTransferChunks(packets, X6H.chunkSize));
    return {
      packets: packets.length,
      bytes: writes.reduce((total, write) => total + write.length, 0),
      writes: writes.length,
      ms: Date.now() - started,
    };
  }, []);

  return (
    <View style={styles.container}>
      <Text style={styles.title}>TiMini</Text>
      <Text>
        {X6H.model} · {X6H.width} points · {X6H.dpi} dpi
      </Text>
      <Text style={styles.centered}>
        Job de test : {job.packets} paquets, {job.bytes} octets en {job.writes} écritures BLE, encodé en {job.ms} ms
      </Text>
      <StatusBar style="auto" />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#fff',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    padding: 24,
  },
  title: {
    fontSize: 28,
    fontWeight: '700',
  },
  centered: {
    textAlign: 'center',
  },
});
