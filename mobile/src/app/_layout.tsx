import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

import { PrinterProvider } from '../printer/PrinterProvider';
import { HistoryProvider } from '../state/history';
import { SettingsProvider } from '../state/settings';

export default function RootLayout() {
  return (
    <SettingsProvider>
      <HistoryProvider>
        <PrinterProvider>
          <Stack>
            <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
            <Stack.Screen name="print-task" options={{ title: 'Impression', presentation: 'modal' }} />
          </Stack>
          <StatusBar style="dark" />
        </PrinterProvider>
      </HistoryProvider>
    </SettingsProvider>
  );
}
