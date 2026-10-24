import { Canvas, FilterMode, Image, MipmapMode, type SkImage } from '@shopify/react-native-skia';
import { useState, type ReactNode } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { colors } from './ui';

/** A strip of 58 mm paper; `onWidth` gets the width of its printable 48 mm, in points. */
export function Paper({ children, onWidth }: { children: ReactNode; onWidth: (width: number) => void }) {
  return (
    <View style={styles.paper}>
      <View style={styles.printable} onLayout={(event) => onWidth(event.nativeEvent.layout.width)}>
        {children}
      </View>
    </View>
  );
}

/** A rendered picture at the printable width: linear filtering keeps 1-bit text legible. */
export function PrintedImage({ image, width }: { image: SkImage; width: number }) {
  const height = Math.max(1, Math.round((image.height() * width) / image.width()));
  return (
    <Canvas style={{ width, height }}>
      <Image
        image={image}
        x={0}
        y={0}
        width={width}
        height={height}
        fit="fill"
        sampling={{ filter: FilterMode.Linear, mipmap: MipmapMode.None }}
      />
    </Canvas>
  );
}

/** The ticket as it will print. */
export function TicketPreview({ image }: { image: SkImage | null }) {
  const [width, setWidth] = useState(0);
  return (
    <Paper onWidth={setWidth}>
      {image && width > 0 ? <PrintedImage image={image} width={width} /> : <Text style={styles.placeholder}>Aperçu…</Text>}
    </Paper>
  );
}

const styles = StyleSheet.create({
  paper: {
    backgroundColor: '#FFFFFF',
    alignSelf: 'center',
    width: '92%',
    maxWidth: 420,
    paddingHorizontal: '8%',
    paddingVertical: 18,
    borderRadius: 4,
    shadowColor: '#000000',
    shadowOpacity: 0.12,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: 2 },
  },
  printable: {
    width: '100%',
  },
  placeholder: {
    color: colors.secondary,
    textAlign: 'center',
    paddingVertical: 24,
  },
});
