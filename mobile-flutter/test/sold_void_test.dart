import 'package:axis_transport_flutter/core/api_client.dart';
import 'package:axis_transport_flutter/core/session.dart';
import 'package:axis_transport_flutter/core/theme/axis_theme.dart';
import 'package:axis_transport_flutter/features/sold/sold_today_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/date_symbol_data_local.dart';

class _Api extends ApiClient {
  _Api({required this.canVoid});
  final bool canVoid;
  final voided = <(int, String)>[];

  @override
  Future<List<dynamic>> soldToday({String? date}) async => [
    <String, dynamic>{
      'id': 4,
      'reference': 'AX-TEST-4',
      'route': 'Parakou → Cotonou',
      'seat': '5',
      'passenger_name': 'TEST Awa',
      'passenger_phone': '',
      'amount_fcfa': 6500,
      'status_display': 'Ticket émis',
      'sold_at': '2026-12-19T09:00:00Z',
      'payment': 'Espèces TEST',
      'can_void': canVoid,
    },
  ];

  @override
  Future<void> voidSale(int ticketId, String note) async =>
      voided.add((ticketId, note));
}

Future<_Api> _open(WidgetTester tester, {required bool canVoid}) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 2.0;
  addTearDown(tester.view.reset);
  final api = _Api(canVoid: canVoid);
  final router = GoRouter(
    initialLocation: '/vendus/AX-TEST-4',
    routes: [
      GoRoute(path: '/vendus', builder: (_, _) => const Text('LISTE TEST')),
      GoRoute(
        path: '/vendus/:ref',
        builder: (_, state) =>
            SoldTicketScreen(reference: state.pathParameters['ref']!),
      ),
    ],
  );
  addTearDown(router.dispose);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [apiClientProvider.overrideWithValue(api)],
      child: MaterialApp.router(theme: AxisTheme.light(), routerConfig: router),
    ),
  );
  await tester.pumpAndSettle();
  return api;
}

void main() {
  setUpAll(() async => initializeDateFormatting('fr_FR'));

  testWidgets('Vente par erreur : motif obligatoire, puis annulée', (
    tester,
  ) async {
    final api = await _open(tester, canVoid: true);
    expect(find.textContaining('Espèces TEST'), findsOneWidget);
    await tester.tap(find.byKey(const Key('sold-void')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Annuler la vente'));
    await tester.pumpAndSettle();
    expect(api.voided, isEmpty);
    await tester.tap(find.byKey(const Key('sold-void')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('void-reason')), 'TEST erreur');
    await tester.tap(find.text('Annuler la vente'));
    await tester.pumpAndSettle();
    expect(api.voided, [(4, 'TEST erreur')]);
    expect(find.text('LISTE TEST'), findsOneWidget);
  });

  testWidgets('Délai passé : pas de bouton d’annulation', (tester) async {
    await _open(tester, canVoid: false);
    expect(find.byKey(const Key('sold-void')), findsNothing);
  });
}
