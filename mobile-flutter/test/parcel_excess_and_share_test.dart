import 'package:axis_transport_flutter/core/api_client.dart';
import 'package:axis_transport_flutter/core/models.dart';
import 'package:axis_transport_flutter/core/session.dart';
import 'package:axis_transport_flutter/core/theme/axis_theme.dart';
import 'package:axis_transport_flutter/core/widgets/photo_slots.dart';
import 'package:axis_transport_flutter/features/clients/clients_screen.dart';
import 'package:axis_transport_flutter/features/parcels/staff_parcel_search_screen.dart';
import 'package:axis_transport_flutter/features/staff/presentation/controller_parcel_screen.dart';
import 'package:axis_transport_flutter/shared/parcel_link.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

class _Api extends ApiClient {
  Map<String, dynamic>? created;
  String? searched;

  @override
  Future<Map<String, dynamic>> saleOptions() async => {
    'parcel_base_fcfa': 2000,
    'trips': [
      {
        'id': 9,
        'route_detail': {
          'label': 'Parakou → Cotonou',
          'stops': [
            {'id': 1, 'name': 'Parakou', 'position': 1},
            {'id': 4, 'name': 'Cotonou', 'position': 2},
          ],
        },
        'arrivals': [],
        'departure_at': '2026-11-05T07:00:00Z',
        'available_seats': 40,
        'quotes': [],
      },
    ],
  };

  @override
  Future<List<Place>> locations() async => const [];

  @override
  Future<List<PaymentMethod>> paymentMethods() async => const [];

  @override
  Future<Map<String, dynamic>> createParcel(
    Map<String, dynamic> fields,
    List<List<int>> photos,
  ) async {
    created = fields;
    return {'id': 77, 'tracking_number': '', 'amount': 3000};
  }

  @override
  Future<List<dynamic>> searchStaffParcels(String query) async {
    searched = query;
    return [
      for (final paid in [true, false])
        <String, dynamic>{
          'tracking_number': paid ? 'AX-COL-TEST1' : '',
          'origin': 'Parakou',
          'destination': 'Cotonou',
          'kind': paid ? 'EXCESS_BAGGAGE' : 'SHIPMENT',
          'sender_name': 'TEST Awa',
          'sender_phone': '90000000',
          'recipient_name': 'TEST Dest',
          'recipient_phone': '90000001',
          'amount': 3000,
          'paid': paid,
          'state_label': 'En attente',
        },
    ];
  }
}

Future<void> _pump(WidgetTester tester, _Api api, Widget home) async {
  tester.view.physicalSize = const Size(1080, 4200);
  tester.view.devicePixelRatio = 2.0;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [apiClientProvider.overrideWithValue(api)],
      child: MaterialApp(theme: AxisTheme.light(), home: home),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  setUpAll(() async => initializeDateFormatting('fr_FR'));

  testWidgets('Excédent : ni photo ni destinataire exigés, prix obligatoire', (
    tester,
  ) async {
    final api = _Api();
    await _pump(
      tester,
      api,
      ControllerParcelScreen(
        onCapturePhoto: (_) async =>
            const PhotoSlotItem(id: 'p1', label: 'Photo TEST'),
      ),
    );
    expect(find.text('DESTINATAIRE'), findsOneWidget);
    await tester.tap(find.text('Excédent de bagage'));
    await tester.pumpAndSettle();
    expect(find.text('DESTINATAIRE'), findsNothing);
    expect(find.text('VOYAGEUR'), findsOneWidget);

    // Sans photo : facultative pour un excédent.
    final fields = find.byType(TextField);
    await tester.enterText(fields.at(0), 'TEST Voyageur');
    await tester.enterText(fields.at(1), '90000000');
    await tester.enterText(fields.at(2), 'TEST valise');
    final submit = find.byKey(const Key('parcel-submit'));
    await tester.tap(submit);
    await tester.pumpAndSettle();
    // Le prix de base des colis ne s'applique pas : l'agent doit saisir le prix.
    expect(find.text('Saisissez le prix de l’excédent de bagage.'), findsOneWidget);

    await tester.enterText(fields.at(3), '3000');
    await tester.tap(submit);
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(TextButton, 'Enregistrer'));
    for (var step = 0; step < 50 && api.created == null; step++) {
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 100)),
      );
      await tester.pump();
    }
    expect(api.created?['kind'], 'EXCESS_BAGGAGE');
    expect(api.created?['amount'], '3000');
  });

  testWidgets('Client choisi : expéditeur prérempli, une seule fois', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1080, 4200);
    tester.view.devicePixelRatio = 2.0;
    addTearDown(tester.view.reset);
    final container = ProviderContainer(
      overrides: [apiClientProvider.overrideWithValue(_Api())],
    );
    addTearDown(container.dispose);
    container
        .read(parcelPrefillProvider.notifier)
        .choose('TEST Koffi', '0190000000');
    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: MaterialApp(
          theme: AxisTheme.light(),
          home: const ControllerParcelScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('TEST Koffi'), findsOneWidget);
    expect(find.text('0190000000'), findsOneWidget);
    expect(container.read(parcelPrefillProvider), isNull);
  });

  testWidgets('Recherche : seul un colis payé se partage', (tester) async {
    final api = _Api();
    await _pump(tester, api, const StaffParcelSearchScreen());
    await tester.enterText(find.byKey(const Key('parcel-search')), 'awa');
    await tester.tap(find.byIcon(Icons.search));
    await tester.pumpAndSettle();
    expect(api.searched, 'awa');
    expect(find.textContaining('TEST Awa'), findsNWidgets(2));
    expect(find.text('Excédent de bagage'), findsOneWidget);
    expect(find.text('Partager'), findsOneWidget);
  });

  test('Message partagé : page publique du colis, ou le numéro seul', () {
    expect(
      parcelShareText('AX-COL-TEST1', site: 'https://exemple.test'),
      contains('https://exemple.test/c/AX-COL-TEST1'),
    );
    expect(parcelShareText('AX-COL-TEST1', site: ''), endsWith('AX-COL-TEST1'));
  });
}
