import 'package:axis_transport_flutter/core/api_client.dart';
import 'package:axis_transport_flutter/core/session.dart';
import 'package:axis_transport_flutter/core/session_store.dart';
import 'package:axis_transport_flutter/core/theme/axis_theme.dart';
import 'package:axis_transport_flutter/features/sold/sold_today_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

class _Store extends SessionStore {}

/// Faire le point sur un jour passé : la date choisie part au serveur, qui calcule tout.
class _Api extends ApiClient {
  _Api() : super(store: _Store());
  final dates = <String?>[];

  @override
  Future<List<dynamic>> soldToday({String? date}) async {
    dates.add(date);
    return const [];
  }

  @override
  Future<Map<String, dynamic>> saleSummary({String? date}) async => {
    'sold_tickets': date == null ? 0 : 3,
    'parcels': 1,
    'cash_fcfa': 15000,
    'mobile_money_fcfa': 5000,
  };
}

void main() {
  setUpAll(() => initializeDateFormatting('fr_FR'));

  testWidgets('un jour passé : la liste et le résumé de ce jour viennent du serveur', (tester) async {
    final api = _Api();
    final container = ProviderContainer(overrides: [apiClientProvider.overrideWithValue(api)]);
    addTearDown(container.dispose);
    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: MaterialApp(theme: AxisTheme.light(), home: const SoldTodayScreen(reopenLast: false)),
      ),
    );
    await tester.pumpAndSettle();
    expect(api.dates.last, isNull); // aujourd'hui par défaut
    expect(find.textContaining('aujourd’hui'), findsWidgets);

    container.read(soldDayProvider.notifier).choose(DateTime(2026, 12, 1));
    await tester.pumpAndSettle();
    expect(api.dates.last, '2026-12-01');
    expect(find.textContaining('3 billet(s)'), findsOneWidget);
    expect(find.textContaining('Espèces'), findsOneWidget);
  });
}
