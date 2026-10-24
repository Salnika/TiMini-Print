import MaterialCommunityIcons from '@expo/vector-icons/MaterialCommunityIcons';
import type { ComponentProps, ReactNode } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { newBlock, newTitleBlock, type Align, type Block, type BlockChanges, type TextSize } from '../../render';
import { colors } from '../ui';

type IconName = ComponentProps<typeof MaterialCommunityIcons>['name'];

const ALIGN_ICONS: [Align, IconName][] = [
  ['left', 'format-align-left'],
  ['center', 'format-align-center'],
  ['right', 'format-align-right'],
];

const TEXT_SIZES: [TextSize, string][] = [
  ['normal', 'Normal'],
  ['large', 'Grand'],
  ['title', 'Titre'],
];

const ADDITIONS: { label: string; icon: IconName; make: () => Block }[] = [
  { label: 'Texte', icon: 'format-text', make: () => newBlock('text') },
  { label: 'Titre', icon: 'format-header-1', make: newTitleBlock },
  { label: 'Prix', icon: 'currency-eur', make: () => newBlock('columns') },
  { label: 'Trait', icon: 'minus', make: () => newBlock('rule') },
  { label: 'À remplir', icon: 'draw-pen', make: () => newBlock('fill') },
  { label: 'Cadre', icon: 'crop-square', make: () => newBlock('box') },
  { label: 'Espace', icon: 'arrow-expand-vertical', make: () => newBlock('space') },
];

/** Blocks to add when none is selected. */
export function AddBar({ onAdd }: { onAdd: (block: Block) => void }) {
  return (
    <Bar>
      {ADDITIONS.map(({ label, icon, make }) => (
        <Tool key={label} icon={icon} label={label} onPress={() => onAdd(make())} />
      ))}
    </Bar>
  );
}

/** Settings of the selected block, then moving, deleting and leaving it. */
export function FormatBar({
  block,
  onChange,
  onMove,
  onRemove,
  onDone,
}: {
  block: Block;
  onChange: (changes: BlockChanges) => void;
  onMove: (offset: number) => void;
  onRemove: () => void;
  onDone: () => void;
}) {
  return (
    <Bar end={<Tool label="OK" onPress={onDone} strong />}>
      {block.kind === 'text' ? (
        <>
          {ALIGN_ICONS.map(([align, icon]) => (
            <Tool key={align} icon={icon} active={block.align === align} onPress={() => onChange({ align })} />
          ))}
          <Divider />
          {TEXT_SIZES.map(([size, label]) => (
            <Tool key={size} label={label} active={block.size === size} onPress={() => onChange({ size })} />
          ))}
        </>
      ) : null}
      {block.kind === 'columns' ? (
        <>
          <Tool label="Normal" active={!block.large} onPress={() => onChange({ large: false })} />
          <Tool label="Grand" active={block.large} onPress={() => onChange({ large: true })} />
        </>
      ) : null}
      {block.kind === 'rule' ? (
        <>
          <Tool label="Fin" active={!block.thick} onPress={() => onChange({ thick: false })} />
          <Tool label="Épais" active={block.thick} onPress={() => onChange({ thick: true })} />
        </>
      ) : null}
      {block.kind === 'box' || block.kind === 'space' ? (
        <>
          <Tool icon="minus" onPress={() => onChange({ heightMm: Math.max(1, block.heightMm - 5) })} />
          <Text style={styles.value}>{block.heightMm} mm</Text>
          <Tool icon="plus" onPress={() => onChange({ heightMm: Math.min(300, block.heightMm + 5) })} />
        </>
      ) : null}
      {block.kind !== 'fill' ? <Divider /> : null}
      <Tool icon="arrow-up" onPress={() => onMove(-1)} />
      <Tool icon="arrow-down" onPress={() => onMove(1)} />
      <Tool icon="trash-can-outline" tone="danger" onPress={onRemove} />
    </Bar>
  );
}

function Bar({ children, end }: { children: ReactNode; end?: ReactNode }) {
  return (
    <View style={styles.bar}>
      <ScrollView horizontal keyboardShouldPersistTaps="always" showsHorizontalScrollIndicator={false} contentContainerStyle={styles.items}>
        {children}
      </ScrollView>
      {end}
    </View>
  );
}

function Tool({
  icon,
  label,
  active = false,
  strong = false,
  tone = 'plain',
  onPress,
}: {
  icon?: IconName;
  label?: string;
  active?: boolean;
  strong?: boolean;
  tone?: 'plain' | 'danger';
  onPress: () => void;
}) {
  const color = tone === 'danger' ? colors.danger : active ? '#FFFFFF' : colors.accent;
  return (
    <Pressable onPress={onPress} hitSlop={4} style={({ pressed }) => [styles.tool, active && styles.active, pressed && styles.pressed]}>
      {icon ? <MaterialCommunityIcons name={icon} size={22} color={color} /> : null}
      {label ? <Text style={[styles.label, { color }, strong && styles.strong]}>{label}</Text> : null}
    </Pressable>
  );
}

function Divider() {
  return <View style={styles.divider} />;
}

const styles = StyleSheet.create({
  bar: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: colors.card,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.separator,
    paddingRight: 8,
  },
  items: {
    alignItems: 'center',
    gap: 4,
    paddingHorizontal: 8,
    paddingVertical: 8,
  },
  tool: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    minHeight: 36,
    minWidth: 36,
    paddingHorizontal: 8,
    borderRadius: 8,
    justifyContent: 'center',
  },
  active: {
    backgroundColor: colors.accent,
  },
  pressed: {
    opacity: 0.5,
  },
  label: {
    fontSize: 15,
  },
  strong: {
    fontWeight: '600',
  },
  value: {
    fontSize: 15,
    color: colors.text,
    minWidth: 56,
    textAlign: 'center',
    fontVariant: ['tabular-nums'],
  },
  divider: {
    width: StyleSheet.hairlineWidth,
    height: 24,
    backgroundColor: colors.separator,
    marginHorizontal: 4,
  },
});
