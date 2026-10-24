import type { ReactNode } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';

import { PHASE_LABELS, usePrinter } from '../printer/PrinterProvider';

export const colors = {
  background: '#F2F2F7',
  card: '#FFFFFF',
  text: '#111114',
  secondary: '#6C6C72',
  separator: '#D9D9DE',
  accent: '#0A64D8',
  success: '#1B7F3B',
  warning: '#A35F00',
  danger: '#C42B2B',
};

export function Section({ title, footer, children }: { title?: string; footer?: string; children: ReactNode }) {
  return (
    <View style={styles.section}>
      {title ? <Text style={styles.sectionTitle}>{title}</Text> : null}
      <View style={styles.card}>{children}</View>
      {footer ? <Text style={styles.footer}>{footer}</Text> : null}
    </View>
  );
}

export function Separator() {
  return <View style={styles.separator} />;
}

export function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.row}>
      <Text style={styles.rowLabel}>{label}</Text>
      <Text style={styles.rowValue}>{value}</Text>
    </View>
  );
}

export function Button({
  label,
  onPress,
  disabled = false,
  tone = 'plain',
}: {
  label: string;
  onPress: () => void;
  disabled?: boolean;
  tone?: 'plain' | 'danger';
}) {
  return (
    <Pressable onPress={onPress} disabled={disabled} style={({ pressed }) => [styles.row, pressed && styles.pressed]}>
      <Text style={[styles.buttonLabel, tone === 'danger' && styles.danger, disabled && styles.disabledLabel]}>{label}</Text>
    </Pressable>
  );
}

/** The main action of a screen; shows what the printer is doing while it works. */
export function PrintButton({ onPress, disabled = false, label = 'Imprimer' }: { onPress: () => void; disabled?: boolean; label?: string }) {
  const { phase } = usePrinter();
  const busy = phase !== 'idle';
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled || busy}
      style={({ pressed }) => [styles.printButton, (disabled || busy) && styles.printButtonDisabled, pressed && styles.pressed]}
    >
      {busy ? <ActivityIndicator color="#FFFFFF" /> : null}
      <Text style={styles.printLabel}>{busy ? PHASE_LABELS[phase] : label}</Text>
    </Pressable>
  );
}

export type StatusTone = 'success' | 'warning' | 'error';

export interface StatusMessage {
  text: string;
  tone: StatusTone;
}

export function StatusLine({ message }: { message: StatusMessage | null }) {
  if (!message) {
    return null;
  }
  return <Text style={[styles.status, { color: TONE_COLORS[message.tone] }]}>{message.text}</Text>;
}

const TONE_COLORS: Record<StatusTone, string> = {
  success: colors.success,
  warning: colors.warning,
  error: colors.danger,
};

export function Stepper({
  label,
  value,
  onChange,
  min,
  max,
  step = 1,
  unit,
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
  min: number;
  max: number;
  step?: number;
  unit?: string;
}) {
  const set = (next: number) => onChange(Math.min(max, Math.max(min, next)));
  return (
    <View style={styles.row}>
      <Text style={styles.rowLabel}>{label}</Text>
      <View style={styles.stepper}>
        <StepButton symbol="−" disabled={value <= min} onPress={() => set(value - step)} />
        <Text style={styles.stepperValue}>{unit ? `${value} ${unit}` : value}</Text>
        <StepButton symbol="+" disabled={value >= max} onPress={() => set(value + step)} />
      </View>
    </View>
  );
}

function StepButton({ symbol, disabled, onPress }: { symbol: string; disabled: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      hitSlop={6}
      style={({ pressed }) => [styles.stepButton, pressed && styles.pressed, disabled && styles.stepButtonDisabled]}
    >
      <Text style={styles.stepSymbol}>{symbol}</Text>
    </Pressable>
  );
}

export const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: colors.background,
  },
  content: {
    padding: 16,
    gap: 16,
    paddingBottom: 48,
  },
  section: {
    gap: 6,
  },
  sectionTitle: {
    fontSize: 13,
    textTransform: 'uppercase',
    color: colors.secondary,
    marginLeft: 16,
  },
  card: {
    backgroundColor: colors.card,
    borderRadius: 12,
    overflow: 'hidden',
  },
  footer: {
    fontSize: 13,
    color: colors.secondary,
    marginHorizontal: 16,
    lineHeight: 18,
  },
  separator: {
    height: StyleSheet.hairlineWidth,
    backgroundColor: colors.separator,
    marginLeft: 16,
  },
  row: {
    minHeight: 48,
    paddingHorizontal: 16,
    paddingVertical: 10,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
  },
  rowLabel: {
    fontSize: 16,
    color: colors.text,
    flexShrink: 1,
  },
  rowValue: {
    fontSize: 16,
    color: colors.secondary,
    flexShrink: 1,
    textAlign: 'right',
  },
  input: {
    fontSize: 16,
    color: colors.text,
    paddingHorizontal: 16,
    paddingVertical: 12,
    minHeight: 48,
  },
  buttonLabel: {
    fontSize: 16,
    color: colors.accent,
  },
  danger: {
    color: colors.danger,
  },
  disabledLabel: {
    color: colors.secondary,
  },
  pressed: {
    opacity: 0.6,
  },
  printButton: {
    minHeight: 52,
    borderRadius: 12,
    backgroundColor: colors.accent,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 10,
  },
  printButtonDisabled: {
    backgroundColor: '#8FB3E6',
  },
  printLabel: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '600',
  },
  status: {
    fontSize: 15,
    textAlign: 'center',
    marginTop: -6,
  },
  stepper: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
  },
  stepperValue: {
    minWidth: 64,
    textAlign: 'center',
    fontSize: 16,
    fontVariant: ['tabular-nums'],
    color: colors.text,
  },
  stepButton: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: colors.background,
    alignItems: 'center',
    justifyContent: 'center',
  },
  stepButtonDisabled: {
    opacity: 0.35,
  },
  stepSymbol: {
    fontSize: 20,
    color: colors.accent,
    lineHeight: 22,
  },
  hint: {
    fontSize: 13,
    color: colors.secondary,
    lineHeight: 18,
  },
});
