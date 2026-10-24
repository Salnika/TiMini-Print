import { Alert, FlatList, Pressable, Text, View } from 'react-native';

import { usePrintAction } from '../../components/hooks';
import { Separator, StatusLine, colors, styles } from '../../components/ui';
import { usePrinter } from '../../printer/PrinterProvider';
import { buildTaskMarkup, renderReceipt } from '../../render';
import { entryTask, useHistory, type HistoryEntry } from '../../state/history';
import { layoutOptions, useSettings } from '../../state/settings';

function formatDate(time: number): string {
  return new Date(time).toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export default function HistoryScreen() {
  const { settings } = useSettings();
  const { entries, record, remove } = useHistory();
  const { phase } = usePrinter();
  const { run, message } = usePrintAction();

  async function reprint(entry: HistoryEntry) {
    const task = entryTask(entry);
    if (await run(renderReceipt(buildTaskMarkup(task), layoutOptions(settings)).raster)) {
      record(task);
    }
  }

  function choose(entry: HistoryEntry) {
    Alert.alert(entry.title, entry.description || undefined, [
      { text: 'Réimprimer', onPress: () => void reprint(entry) },
      { text: 'Supprimer', style: 'destructive', onPress: () => remove(entry.id) },
      { text: 'Annuler', style: 'cancel' },
    ]);
  }

  return (
    <FlatList
      style={styles.screen}
      contentContainerStyle={{ padding: 16, paddingBottom: 48 }}
      data={entries}
      keyExtractor={(entry) => entry.id}
      ListHeaderComponent={
        message ? (
          <View style={{ marginBottom: 16, marginTop: 6 }}>
            <StatusLine message={message} />
          </View>
        ) : undefined
      }
      ListEmptyComponent={<Text style={[styles.hint, { textAlign: 'center', marginTop: 32 }]}>Les tâches imprimées apparaissent ici.</Text>}
      renderItem={({ item, index }) => (
        <View style={[styles.card, { borderRadius: 0 }, index === 0 && topCorners, index === entries.length - 1 && bottomCorners]}>
          {index > 0 ? <Separator /> : null}
          <Pressable
            onPress={() => choose(item)}
            disabled={phase !== 'idle'}
            style={({ pressed }) => [{ paddingHorizontal: 16, paddingVertical: 12, gap: 2 }, pressed && styles.pressed]}
          >
            <Text style={{ fontSize: 16, fontWeight: '600', color: colors.text }} numberOfLines={1}>
              {item.title}
            </Text>
            <Text style={styles.hint} numberOfLines={1}>
              {`Créée le ${formatDate(item.createdAt)}${item.due ? ` · échéance ${item.due}` : ''}`}
            </Text>
          </Pressable>
        </View>
      )}
    />
  );
}

const topCorners = { borderTopLeftRadius: 12, borderTopRightRadius: 12 };
const bottomCorners = { borderBottomLeftRadius: 12, borderBottomRightRadius: 12 };
