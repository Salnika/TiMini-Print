import { useEffect, useMemo } from 'react';
import { Text } from 'react-native';

import { X6H } from '../../protocol';
import { blockLines, renderLines, type Block } from '../../render';
import { PrintedImage } from '../TicketPreview';
import { colors } from '../ui';

/** Long enough for the next picture to be on screen. */
const DISPOSE_DELAY_MS = 1000;

/** A block drawn exactly as it prints. */
export function BlockImage({ block, columns, lineSpacing, width }: { block: Block; columns: number; lineSpacing: number; width: number }) {
  const rendered = useMemo(() => {
    const lines = blockLines(block);
    return lines.length > 0 ? renderLines(lines, { width: X6H.width, dpi: X6H.dpi, columns, lineSpacing }) : null;
  }, [block, columns, lineSpacing]);
  useEffect(() => {
    const image = rendered?.image;
    // Skia pictures hold native memory that the JS garbage collector does not see.
    return () => {
      if (image) {
        setTimeout(() => image.dispose(), DISPOSE_DELAY_MS);
      }
    };
  }, [rendered]);
  if (!rendered) {
    return <Text style={{ color: colors.secondary, paddingVertical: 6 }}>Bloc vide</Text>;
  }
  return <PrintedImage image={rendered.image} width={width} />;
}
