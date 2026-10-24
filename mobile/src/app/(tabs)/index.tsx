import { useMemo, useState } from 'react';
import { ScrollView, Text, TextInput, View } from 'react-native';

import { TicketPreview } from '../../components/TicketPreview';
import { useMinuteClock, usePrintAction, useRenderedReceipt } from '../../components/hooks';
import { PrintButton, Section, Separator, StatusLine, Stepper, colors, styles } from '../../components/ui';
import { buildTaskMarkup, renderReceipt, type Task } from '../../render';
import { useHistory } from '../../state/history';
import { layoutOptions, useSettings } from '../../state/settings';

export default function TaskScreen() {
  const { settings } = useSettings();
  const { record } = useHistory();
  const { run, message } = usePrintAction();
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [due, setDue] = useState('');
  const [notesHeightMm, setNotesHeightMm] = useState(settings.notesHeightMm);
  const now = useMinuteClock();

  const task = (created: Date): Task => ({
    title: title.trim(),
    description: description.trim(),
    due: due.trim(),
    notesHeightMm,
    created,
  });
  const previewMarkup = useMemo(
    () =>
      buildTaskMarkup({
        title: title.trim() || 'Titre de la tâche',
        description: description.trim(),
        due: due.trim(),
        notesHeightMm,
        created: now,
      }),
    [title, description, due, notesHeightMm, now],
  );
  const { rendered } = useRenderedReceipt(previewMarkup, layoutOptions(settings));

  async function print() {
    const printed = task(new Date());
    const { raster } = renderReceipt(buildTaskMarkup(printed), layoutOptions(settings));
    if (await run(raster)) {
      record(printed);
      setTitle('');
      setDescription('');
      setDue('');
    }
  }

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets>
      <Section>
        <TextInput
          style={[styles.input, { fontSize: 18, fontWeight: '600' }]}
          placeholder="Titre de la tâche"
          placeholderTextColor={colors.secondary}
          value={title}
          onChangeText={setTitle}
          returnKeyType="done"
        />
        <Separator />
        <TextInput
          style={[styles.input, { minHeight: 88 }]}
          placeholder="Description (facultative)"
          placeholderTextColor={colors.secondary}
          value={description}
          onChangeText={setDescription}
          multiline
          textAlignVertical="top"
        />
        <Separator />
        <TextInput
          style={styles.input}
          placeholder="Échéance (vide : ligne à remplir à la main)"
          placeholderTextColor={colors.secondary}
          value={due}
          onChangeText={setDue}
          returnKeyType="done"
        />
        <Separator />
        <Stepper label="Cadre de notes" value={notesHeightMm} onChange={setNotesHeightMm} min={10} max={150} step={5} unit="mm" />
      </Section>
      <PrintButton onPress={print} disabled={!title.trim()} />
      <StatusLine message={message} />
      <View style={{ gap: 8 }}>
        <Text style={styles.hint}>Aperçu</Text>
        <TicketPreview image={rendered?.image ?? null} />
      </View>
    </ScrollView>
  );
}
