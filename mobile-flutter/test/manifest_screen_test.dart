import 'package:axis_transport_flutter/core/api_client.dart';
import 'package:axis_transport_flutter/core/models.dart';
import 'package:axis_transport_flutter/core/session.dart';
import 'package:axis_transport_flutter/core/theme/axis_theme.dart';
import 'package:axis_transport_flutter/features/staff/presentation/manifest_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

class _Session extends SessionNotifier {
  _Session(this.role);
  final String role;
  @override
  SessionState build() => SessionState(
    ready: true,
    user: User(
      id: 1,
      username: 'TEST.agent',
      firstName: 'TEST',
      lastName: '',
      phone: '',
      role: role,
    ),
  );
}

class _Api extends ApiClient {
  final checked = <(String, int?)>[];

  @override
  Future<List<dynamic>> manifestTrips() async => [
    <String, dynamic>{
      'id': 5,
      'label': 'Parakou → Cotonou',
      'departure_at': '2099-01-01T07:00:00+01:00',
    },
  ];

  @override
  Future<Map<String, dynamic>> manifest(int tripId) async => {
    'seats': {'occupied': 2, 'capacity': 43, 'checked': checked.length},
    'passengers': [
      for (final (index, name) in ['TEST Afoussa', 'TEST Koffi'].indexed)
        <String, dynamic>{
          'order': index + 1,
          'name': name,
          'phone': '01 90 00 00 0$index',
          'seat': '${index + 5}',
          'reference': 'AX-TEST-$index',
          'from': 'Parakou',
          'to': 'Cotonou',
          'boarding': '',
          'status': 'ISSUED',
          'status_display': 'Ticket émis',
          'paid': true,
          'channel': 'Guichet',
          'sold_by': 'TEST Collègue',
        },
    ],
  };

  @override
  Future<Map<String, dynamic>> validateTicket(
    String qrToken, {
    int? expectedTripId,
  }) async {
    checked.add((qrToken, expectedTripId));
    return {'status': 'SUCCESS'};
  }
}

Future<_Api> _open(WidgetTester tester, String role) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 2.0;
  addTearDown(tester.view.reset);
  final api = _Api();
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        apiClientProvider.overrideWithValue(api),
        sessionProvider.overrideWith(() => _Session(role)),
      ],
      child: MaterialApp(theme: AxisTheme.light(), home: const ManifestScreen()),
    ),
  );
  await tester.pumpAndSettle();
  return api;
}

void main() {
  setUpAll(() async => initializeDateFormatting('fr_FR'));

  testWidgets(
    'Contrôleur : cherche un passager, voit son code et valide le billet',
    (tester) async {
      final api = await _open(tester, 'CONTROLLER');
      await tester.enterText(
        find.byKey(const Key('manifest-search')),
        'afoussa',
      );
      await tester.pumpAndSettle();
      expect(find.textContaining('TEST Koffi'), findsNothing);
      await tester.tap(find.byKey(const Key('passenger-AX-TEST-0')));
      await tester.pumpAndSettle();
      expect(find.text('AX-TEST-0'), findsOneWidget);
      expect(find.text('Téléphone : 01 90 00 00 00'), findsOneWidget);
      expect(find.text('Vendu par : TEST Collègue'), findsOneWidget);
      await tester.tap(find.byKey(const Key('manifest-check')));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(TextButton, 'Valider'));
      await tester.pumpAndSettle();
      expect(api.checked, [('AX-TEST-0', 5)]);
      expect(find.text('Billet validé.'), findsOneWidget);
    },
  );

  testWidgets('Guichet : voit le billet mais ne le valide pas', (tester) async {
    await _open(tester, 'COUNTER');
    await tester.enterText(
      find.byKey(const Key('manifest-search')),
      '0190000001',
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('passenger-AX-TEST-1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('manifest-copy')), findsOneWidget);
    expect(find.byKey(const Key('manifest-check')), findsNothing);
  });
}
