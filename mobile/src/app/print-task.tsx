// Target of timini://print-task?title=…&description=…&due=…&notes=…, for Shortcuts and Siri:
// prints the task card as soon as the app opens on it.
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useState } from 'react';
import { ScrollView, Text } from 'react-native';

import { TicketPreview } from '../components/TicketPreview';
import { usePrintAction, useRenderedReceipt } from '../components/hooks';
import { Button, PrintButton, Section, StatusLine, styles } from '../components/ui';
import { buildTaskMarkup, renderReceipt, type Task } from '../render';
import { useHistory } from '../state/history';
import { layoutOptions, useSettings } from '../state/settings';

type Param = string | string[] | undefined;

function single(value: Param): string {
  return (Array.isArray(value) ? value[0] : value)?.trim() ?? '';
}

export default function PrintTaskScreen() {
  const params = useLocalSearchParams<{ title?: string; description?: string; due?: string; notes?: string }>();
  const { settings } = useSettings();
  const { record } = useHistory();
  const { run, message } = usePrintAction();
  const [created] = useState(() => new Date());

  const title = single(params.title);
  const description = single(params.description);
  const due = single(params.due);
  const notes = Number(single(params.notes));
  const notesHeightMm = Number.isFinite(notes) && notes >= 5 && notes <= 300 ? Math.round(notes) : settings.notesHeightMm;

  const task: Task = useMemo(
    () => ({ title, description, due, notesHeightMm, created }),
    [title, description, due, notesHeightMm, created],
  );
  const markup = useMemo(() => buildTaskMarkup(task), [task]);
  const options = layoutOptions(settings);
  const { rendered } = useRenderedReceipt(markup, options);

  async function print() {
    if (await run(renderReceipt(markup, options).raster)) {
      record(task);
    }
  }

  // Prints once on arrival; a timer rather than a direct call keeps one print in Strict Mode.
  useEffect(() => {
    if (!title) {
      return;
    }
    const timer = setTimeout(() => void print(), 0);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only when a new task arrives.
  }, [markup]);

  function close() {
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace('/');
    }
  }

  // The modal's header is translucent: the content starts below it.
  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content} contentInsetAdjustmentBehavior="automatic">
      {title ? (
        <>
          <PrintButton onPress={print} label="Imprimer à nouveau" />
          <StatusLine message={message} />
        </>
      ) : (
        <Text style={styles.hint}>Il manque le titre : timini://print-task?title=…</Text>
      )}
      <Section>
        <Button label="Fermer" onPress={close} />
      </Section>
      {title ? <TicketPreview image={rendered?.image ?? null} /> : null}
    </ScrollView>
  );
}
