import { Platform, StyleSheet, TextInput, View, type TextStyle } from 'react-native';

import type { Block, BlockChanges, FontSizes } from '../../render';

/** Links the text fields to the format bar shown above the iOS keyboard. */
export const FORMAT_BAR_ID = 'ticket-format-bar';

/** Helvetica Bold, the printed font. */
const PRINT_FONT: TextStyle = Platform.select<TextStyle>({ ios: { fontFamily: 'Helvetica-Bold' }, default: { fontWeight: 'bold' } });

export function isEditable(block: Block): boolean {
  return block.kind === 'text' || block.kind === 'columns' || block.kind === 'fill';
}

/** The selected block typed in place, in the printed font and size. */
export function BlockEditor({
  block,
  sizes,
  scale,
  onChange,
}: {
  block: Block;
  sizes: FontSizes;
  /** Points per printer dot. */
  scale: number;
  onChange: (changes: BlockChanges) => void;
}) {
  const font = (dots: number): TextStyle => ({ ...PRINT_FONT, fontSize: dots * scale, color: '#000000', padding: 0, margin: 0 });
  const field = { inputAccessoryViewID: FORMAT_BAR_ID, placeholderTextColor: '#9A9AA0' };
  switch (block.kind) {
    case 'text': {
      const dots = block.size === 'title' ? sizes.title : block.size === 'large' ? sizes.strong : sizes.normal;
      return (
        <TextInput
          {...field}
          autoFocus
          multiline
          // Without scrolling, iOS grows the field with the text instead of scrolling it.
          scrollEnabled={false}
          value={block.text}
          onChangeText={(text) => onChange({ text })}
          placeholder={block.size === 'title' ? 'Titre' : 'Texte'}
          style={[font(dots), { textAlign: block.align }]}
        />
      );
    }
    case 'columns': {
      const dots = block.large ? sizes.strong : sizes.normal;
      return (
        <View style={styles.row}>
          <TextInput
            {...field}
            autoFocus
            value={block.label}
            onChangeText={(label) => onChange({ label })}
            placeholder="Libellé"
            style={[font(dots), styles.label]}
          />
          <TextInput
            {...field}
            value={block.value}
            onChangeText={(value) => onChange({ value })}
            placeholder="0,00 €"
            style={[font(dots), styles.value]}
          />
        </View>
      );
    }
    case 'fill':
      return (
        <View style={styles.row}>
          <TextInput
            {...field}
            autoFocus
            value={block.label}
            onChangeText={(label) => onChange({ label })}
            placeholder="Libellé"
            style={font(sizes.normal)}
          />
          <View style={[styles.fillLine, { borderBottomWidth: Math.max(1, 2 * scale) }]} />
        </View>
      );
    default:
      return null;
  }
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    gap: 8,
  },
  label: {
    flex: 1,
  },
  value: {
    minWidth: '22%',
    textAlign: 'right',
  },
  fillLine: {
    flex: 1,
    borderBottomColor: '#000000',
    marginBottom: 4,
  },
});
