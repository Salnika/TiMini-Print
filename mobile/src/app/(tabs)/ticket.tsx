// Visual ticket editor: the ticket is a list of blocks on a strip of paper. The selected text block
// is typed in place, in the printed font and size; every other block is drawn as it will print.
import { useEffect, useMemo, useState } from 'react';
import { Alert, InputAccessoryView, Keyboard, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { Paper } from '../../components/TicketPreview';
import { usePrintAction } from '../../components/hooks';
import { BlockEditor, FORMAT_BAR_ID, isEditable } from '../../components/ticket/BlockEditor';
import { BlockImage } from '../../components/ticket/BlockImage';
import { AddBar, FormatBar } from '../../components/ticket/Toolbars';
import { PrintButton, StatusLine, colors, styles as ui } from '../../components/ui';
import { X6H } from '../../protocol';
import {
  applyChanges,
  exampleTicket,
  isBlankBlock,
  parseBlocks,
  receiptFontSizes,
  renderLines,
  ticketLines,
  type Block,
  type BlockChanges,
} from '../../render';
import { layoutOptions, useSettings } from '../../state/settings';
import { loadJson, saveJson } from '../../state/storage';

const BLOCKS_KEY = 'ticket-blocks';
/** Rules are a few dots high on paper: a larger area to tap them. */
const RULE_HIT_SLOP = { top: 10, bottom: 10 };

/** The saved ticket, without a block left empty when the app was closed. */
function loadBlocks(): Block[] {
  return parseBlocks(loadJson<unknown>(BLOCKS_KEY, null))?.filter((block) => !isBlankBlock(block)) ?? exampleTicket();
}

export default function TicketScreen() {
  const { settings } = useSettings();
  const { run, message } = usePrintAction();
  const [blocks, setBlocks] = useState<Block[]>(loadBlocks);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [paperWidth, setPaperWidth] = useState(0);
  useEffect(() => saveJson(BLOCKS_KEY, blocks), [blocks]);

  const { columns, lineSpacing } = settings;
  const sizes = useMemo(() => receiptFontSizes({ width: X6H.width, dpi: X6H.dpi, columns, lineSpacing }), [columns, lineSpacing]);
  const selected = blocks.find((block) => block.id === selectedId) ?? null;

  /** Moves the selection; the block left is dropped if nothing was typed in it. */
  function select(id: string | null) {
    if (id === selectedId) {
      return;
    }
    const left = selectedId;
    const next = blocks.find((block) => block.id === id);
    setBlocks((current) => current.filter((block) => block.id !== left || !isBlankBlock(block)));
    setSelectedId(id);
    if (!next || !isEditable(next)) {
      Keyboard.dismiss();
    }
  }

  function change(id: string, changes: BlockChanges) {
    setBlocks((current) => current.map((item) => (item.id === id ? applyChanges(item, changes) : item)));
  }

  /** Inserts a block after the selected one, or at the end. */
  function add(block: Block) {
    const left = selectedId;
    setBlocks((current) => {
      const index = current.findIndex((item) => item.id === left);
      const at = index < 0 ? current.length : index + 1;
      return [...current.slice(0, at), block, ...current.slice(at)].filter((item) => item.id !== left || !isBlankBlock(item));
    });
    setSelectedId(block.id);
  }

  function move(offset: number) {
    setBlocks((current) => {
      const index = current.findIndex((item) => item.id === selectedId);
      const target = index + offset;
      if (index < 0 || target < 0 || target >= current.length) {
        return current;
      }
      const next = [...current];
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  }

  function remove() {
    setBlocks((current) => current.filter((item) => item.id !== selectedId));
    setSelectedId(null);
    Keyboard.dismiss();
  }

  function confirmReplace(title: string, action: string, nextBlocks: () => Block[]) {
    Alert.alert(title, undefined, [
      { text: 'Annuler', style: 'cancel' },
      {
        text: action,
        style: 'destructive',
        onPress: () => {
          setSelectedId(null);
          setBlocks(nextBlocks());
        },
      },
    ]);
  }

  async function print() {
    select(null);
    await run(renderLines(ticketLines(blocks), layoutOptions(settings)).raster);
  }

  const formatBar = selected ? (
    <FormatBar
      block={selected}
      onChange={(changes) => change(selected.id, changes)}
      onMove={move}
      onRemove={remove}
      onDone={() => select(null)}
    />
  ) : null;

  return (
    <View style={ui.screen}>
      <ScrollView style={styles.scroll} contentContainerStyle={ui.content} keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets>
        <PrintButton onPress={print} disabled={ticketLines(blocks).length === 0} />
        <StatusLine message={message} />
        <Pressable onPress={() => select(null)}>
          <Paper onWidth={setPaperWidth}>
            {paperWidth > 0
              ? blocks.map((block) => {
                  const isSelected = block.id === selectedId;
                  return (
                    <Pressable
                      key={block.id}
                      onPress={() => select(block.id)}
                      hitSlop={block.kind === 'rule' ? RULE_HIT_SLOP : undefined}
                      style={isSelected ? styles.selected : undefined}
                    >
                      {isSelected && isEditable(block) ? (
                        <BlockEditor
                          block={block}
                          sizes={sizes}
                          scale={paperWidth / X6H.width}
                          onChange={(changes) => change(block.id, changes)}
                        />
                      ) : (
                        <BlockImage block={block} columns={columns} lineSpacing={lineSpacing} width={paperWidth} />
                      )}
                    </Pressable>
                  );
                })
              : null}
            {blocks.length === 0 ? <Text style={styles.empty}>Ticket vide : ajoute un bloc avec la barre du bas.</Text> : null}
          </Paper>
        </Pressable>
        <View style={styles.actions}>
          <Pressable onPress={() => confirmReplace("Remettre l'exemple ?", 'Remettre', exampleTicket)}>
            <Text style={styles.action}>Remettre l&apos;exemple</Text>
          </Pressable>
          <Pressable onPress={() => confirmReplace('Tout effacer ?', 'Effacer', () => [])}>
            <Text style={[styles.action, { color: colors.danger }]}>Tout effacer</Text>
          </Pressable>
        </View>
      </ScrollView>
      {formatBar ?? <AddBar onAdd={add} />}
      {/* While typing, iOS shows the same bar above the keyboard. */}
      {Platform.OS === 'ios' ? <InputAccessoryView nativeID={FORMAT_BAR_ID}>{formatBar}</InputAccessoryView> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  scroll: {
    flex: 1,
  },
  selected: {
    backgroundColor: 'rgba(10, 100, 216, 0.08)',
    outlineColor: colors.accent,
    outlineStyle: 'solid',
    outlineWidth: 1,
    outlineOffset: 3,
    borderRadius: 2,
  },
  empty: {
    color: colors.secondary,
    textAlign: 'center',
    paddingVertical: 24,
  },
  actions: {
    flexDirection: 'row',
    justifyContent: 'center',
    gap: 28,
  },
  action: {
    fontSize: 15,
    color: colors.accent,
  },
});
