import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, Text, View } from 'react-native';

import { usePrintAction } from '../../components/hooks';
import { Button, Row, Section, Separator, StatusLine, Stepper, colors, styles, type StatusMessage } from '../../components/ui';
import { isX6h, scanPrinters, type FoundPrinter } from '../../printer/ble';
import { describeOutcome, usePrinter } from '../../printer/PrinterProvider';
import { renderReceipt } from '../../render';
import { DEFAULT_APP_SETTINGS, layoutOptions, useSettings, type AppSettings } from '../../state/settings';

const TEST_TICKET = `# TiMini
^ Ticket de test
---
Énergie | {energy}
Densité | {blackening}
Vitesse | {printSpeed}
===
^ **Tout est en ordre**`;

function testTicket(settings: AppSettings): string {
  return TEST_TICKET.replace(/\{(\w+)\}/g, (_, key: keyof AppSettings) => String(settings[key]));
}

function formatMs(ms: number): string {
  return `${(ms / 1000).toFixed(1).replace('.', ',')} s`;
}

export default function PrinterScreen() {
  const { settings, update } = useSettings();
  const { connected, lastPrint, phase, feed, retract, disconnect } = usePrinter();
  const { run, message } = usePrintAction();
  const [paperMessage, setPaperMessage] = useState<StatusMessage | null>(null);
  const [scanning, setScanning] = useState(false);
  const [found, setFound] = useState<FoundPrinter[]>([]);
  const [scanError, setScanError] = useState<string | null>(null);
  const busy = phase !== 'idle';

  useEffect(() => {
    if (!scanning) {
      return;
    }
    const stop = scanPrinters(
      (printer) =>
        setFound((current) =>
          current.some((item) => item.id === printer.id)
            ? current
            : [...current, printer].sort((a, b) => Number(isX6h(b.name)) - Number(isX6h(a.name)) || a.name.localeCompare(b.name)),
        ),
      (error) => {
        setScanError(error.message);
        setScanning(false);
      },
    );
    const timer = setTimeout(() => setScanning(false), 15_000);
    return () => {
      clearTimeout(timer);
      stop();
    };
  }, [scanning]);

  function startScan() {
    setFound([]);
    setScanError(null);
    setScanning(true);
  }

  function choose(printer: FoundPrinter) {
    setScanning(false);
    void disconnect();
    update({ printer: { id: printer.id, name: printer.name } });
  }

  async function paper(action: () => Promise<void>) {
    setPaperMessage(null);
    try {
      await action();
    } catch (caught) {
      setPaperMessage({ text: caught instanceof Error ? caught.message : String(caught), tone: 'error' });
    }
  }

  const tuning = (key: 'energy' | 'blackening' | 'printSpeed' | 'lineSpacing' | 'columns' | 'notesHeightMm') => ({
    value: settings[key],
    onChange: (value: number) => update({ [key]: value }),
  });

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Section
        title="Imprimante"
        footer={
          settings.printer
            ? "La liaison se ferme après une minute sans impression, pour laisser l'imprimante au Mac."
            : 'Aucune imprimante choisie : la première X6h trouvée sera utilisée.'
        }
      >
        <Row label={settings.printer?.name ?? 'Aucune'} value={connected ? 'Connectée' : 'Non connectée'} />
        <Separator />
        <Button label={scanning ? 'Recherche…' : 'Chercher une imprimante'} onPress={startScan} disabled={scanning || busy} />
        {scanning || found.length > 0 ? (
          <>
            {found.map((printer) => (
              <View key={printer.id}>
                <Separator />
                <Pressable onPress={() => choose(printer)} style={({ pressed }) => [styles.row, pressed && styles.pressed]}>
                  <Text style={[styles.rowLabel, !isX6h(printer.name) && { color: colors.secondary }]}>{printer.name}</Text>
                  <Text style={styles.rowValue}>{printer.id === settings.printer?.id ? 'Choisie' : printer.rssi !== null ? `${printer.rssi} dBm` : ''}</Text>
                </Pressable>
              </View>
            ))}
            {scanning ? (
              <View style={[styles.row, { justifyContent: 'center' }]}>
                <ActivityIndicator />
              </View>
            ) : null}
          </>
        ) : null}
        {scanError ? <Text style={[styles.hint, { color: colors.danger, padding: 16 }]}>{scanError}</Text> : null}
        {settings.printer ? (
          <>
            <Separator />
            <Button
              label="Oublier cette imprimante"
              tone="danger"
              disabled={busy}
              onPress={() => {
                void disconnect();
                update({ printer: null });
              }}
            />
          </>
        ) : null}
      </Section>

      {lastPrint ? (
        <Section title="Dernière impression">
          <Row label="Résultat" value={describeOutcome(lastPrint)} />
          <Separator />
          <Row label="Envoi" value={`${formatMs(lastPrint.transferMs)} · ${lastPrint.writes} écritures`} />
          <Separator />
          <Row label="État renvoyé" value={lastPrint.deviceState ?? '—'} />
        </Section>
      ) : null}

      <Section
        title="Réglages d'impression"
        footer="C'est l'énergie qui fait la vitesse : 3000 imprime une fiche en 3,4 s, 8000 en 8 s. Sous 2000, presque rien ne s'imprime. Plus de colonnes, c'est un texte plus petit."
      >
        <Stepper label="Énergie" {...tuning('energy')} min={500} max={12000} step={250} />
        <Separator />
        <Stepper label="Densité" {...tuning('blackening')} min={1} max={5} />
        <Separator />
        <Stepper label="Vitesse" {...tuning('printSpeed')} min={1} max={40} />
        <Separator />
        <Stepper label="Colonnes" {...tuning('columns')} min={20} max={60} />
        <Separator />
        <Stepper label="Interligne" {...tuning('lineSpacing')} min={0} max={12} unit="px" />
        <Separator />
        <Stepper label="Cadre de notes" {...tuning('notesHeightMm')} min={10} max={150} step={5} unit="mm" />
        <Separator />
        <Button
          label="Revenir aux réglages calibrés"
          onPress={() => update({ ...DEFAULT_APP_SETTINGS, printer: settings.printer })}
        />
      </Section>

      <Section title="Papier" footer="La X6h déplace le papier par pas d'environ 6 mm.">
        <Button label="Imprimer un ticket de test" disabled={busy} onPress={() => void run(renderReceipt(testTicket(settings), layoutOptions(settings)).raster)} />
        <Separator />
        <Stepper label="Pas d'avance" value={settings.paperStepMm} onChange={(paperStepMm) => update({ paperStepMm })} min={6} max={120} step={6} unit="mm" />
        <Separator />
        <Button label={`Avancer de ${settings.paperStepMm} mm`} disabled={busy} onPress={() => void paper(feed)} />
        <Separator />
        <Button label={`Reculer de ${settings.paperStepMm} mm`} disabled={busy} onPress={() => void paper(retract)} />
      </Section>
      <StatusLine message={message ?? paperMessage} />

      <Section
        title="Raccourcis et Siri"
        footer={
          "Un lien timini://print-task?title=… ouvre TiMini et imprime la fiche. Paramètres : title, description, due (échéance), notes (hauteur en mm). " +
          "Dans Raccourcis : « Demander une entrée », « Encoder l'URL », puis « Ouvrir les URL » avec timini://print-task?title= suivi du texte encodé. " +
          '« Dis Siri » suivi du nom du raccourci le lance.'
        }
      >
        <Row label="Exemple" value="timini://print-task?title=Appeler%20le%20plombier" />
      </Section>
    </ScrollView>
  );
}
