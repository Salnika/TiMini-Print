import Ionicons from '@expo/vector-icons/Ionicons';
import { Tabs } from 'expo-router';
import type { ComponentProps } from 'react';
import type { ColorValue } from 'react-native';

import { colors } from '../../components/ui';

type IconName = ComponentProps<typeof Ionicons>['name'];

function icon(name: IconName) {
  function TabIcon({ color, size }: { color: ColorValue; size: number }) {
    // The tint colors set below are strings.
    return <Ionicons name={name} size={size} color={typeof color === 'string' ? color : undefined} />;
  }
  return TabIcon;
}

export default function TabsLayout() {
  return (
    <Tabs screenOptions={{ tabBarActiveTintColor: colors.accent }}>
      <Tabs.Screen name="index" options={{ title: 'Tâche', headerTitle: 'Nouvelle tâche', tabBarIcon: icon('create-outline') }} />
      <Tabs.Screen name="ticket" options={{ title: 'Ticket', headerTitle: 'Ticket libre', tabBarIcon: icon('receipt-outline') }} />
      <Tabs.Screen name="history" options={{ title: 'Historique', tabBarIcon: icon('time-outline') }} />
      <Tabs.Screen name="printer" options={{ title: 'Imprimante', tabBarIcon: icon('print-outline') }} />
    </Tabs>
  );
}
