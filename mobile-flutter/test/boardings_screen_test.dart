import 'package:axis_transport_flutter/core/api_client.dart';
import 'package:axis_transport_flutter/core/session.dart';
import 'package:axis_transport_flutter/core/session_store.dart';
import 'package:axis_transport_flutter/core/theme/axis_theme.dart';
import 'package:axis_transport_flutter/features/staff/domain/boarding_row.dart';
import 'package:axis_transport_flutter/features/staff/presentation/boardings_screen.dart';
import 'package:axis_transport_flutter/features/trips/domain/segment_offer.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/layout_audit.dart';

class _Api extends ApiClient {
  _Api() : super(store: SessionStore());
  final saved = <(int, String)>[];

  @override
  Future<Map<String, dynamic>> saleOptions() async => {
    'trips': [
      {'id': 7, 'route_detail': {'label': 'Parakou → Cotonou'}, 'departure_at': '2027-03-10T06:00:00Z', 'available_seats': 4, 'quotes': <Object>[]},
    ],
  };

  @override
  Future<List<BoardingRow>> tripBoardings(int trip) async => [
    BoardingRow.fromJson(const {
      'booking': 3, 'seat': '12', 'name': 'Passager TEST', 'city': 'Savè', 'phone': '90000099',
      'emergency_contact': '90000098', 'checked': false,
    }),
  ];

  @override
  Future<void> saveEmergencyContact(int booking, String value) async => saved.add((booking, value));
}

Widget _app(_Api api) => ProviderScope(
  overrides: [apiClientProvider.overrideWithValue(api)],
  child: MaterialApp(theme: AxisTheme.light(), home: const BoardingsScreen()),
);

void main() {
  testWidgets('montées à confirmer : ville, siège, téléphone, urgence modifiable', (tester) async {
    final api = _Api();
    await tester.pumpWidget(_app(api));
    await tester.pumpAndSettle();
    expect(find.text('Savè · siège 12'), findsOneWidget);
    expect(find.text('90000099'), findsOneWidget);
    await tester.tap(find.text('Modifier l’urgence'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('emergency-edit')), 'abc');
    await tester.tap(find.text('Enregistrer'));
    await tester.pumpAndSettle();
    expect(api.saved, isEmpty);
    await tester.enterText(find.byKey(const Key('emergency-edit')), '90000097');
    await tester.tap(find.text('Enregistrer'));
    await tester.pumpAndSettle();
    expect(api.saved, [(3, '90000097')]);
  });

  testWidgets('montées à confirmer : aucun débordement', (tester) async {
    expect(await layoutOverflows(tester, () => _app(_Api())), isEmpty);
  });

  test('deux lignes de prix, mot pour mot comme le site', () {
    SegmentOffer offer(Map<String, dynamic> extra) => SegmentOffer.fromJson({
      'origin_id': 1, 'origin': 'Savè', 'destination_id': 2, 'destination': 'Cotonou', 'price_fcfa': 6000, ...extra,
    });
    String money(num amount) => '$amount FCFA';
    expect(
      offer({'intermediate': true, 'online_boarding': true, 'advance_price_fcfa': 6500, 'same_day_price_fcfa': 6000}).priceLines(money),
      ['Réservation la veille, place garantie : 6500 FCFA', 'À bord le jour du voyage : 6000 FCFA, sous réserve de places'],
    );
    expect(
      offer({'intermediate': true, 'online_boarding': true, 'advance_price_fcfa': 6500}).priceLines(money),
      ['Réservation la veille, place garantie : 6500 FCFA'],
    );
    expect(offer({'online_boarding': false, 'same_day_price_fcfa': 6000}).priceLines(money), isEmpty);
  });

  test('l’application envoie sa version et les conditions acceptées', () async {
    final requests = <RequestOptions>[];
    final api = ApiClient(store: SessionStore());
    api.debugDio.interceptors.insert(0, InterceptorsWrapper(onRequest: (options, handler) {
      requests.add(options);
      handler.reject(DioException(requestOptions: options));
    }));
    await expectLater(
      api.reserveBooking(trip: 1, contactPhone: '90000099', emergencyContact: '90000098', passengers: const []),
      throwsA(isA<Exception>()),
    );
    expect(requests.first.headers[appVersionHeader], isNotEmpty);
    final body = requests.first.data as Map;
    expect((body['emergency_contact'], body['terms_version']), ('90000098', salesTermsVersion));
  });
}
