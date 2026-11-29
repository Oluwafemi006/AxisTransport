import 'package:axis_transport_flutter/core/api_client.dart';
import 'package:axis_transport_flutter/core/session.dart';
import 'package:axis_transport_flutter/core/session_store.dart';
import 'package:axis_transport_flutter/core/theme/axis_theme.dart';
import 'package:axis_transport_flutter/features/reports/notifications_screen.dart';
import 'package:axis_transport_flutter/features/reports/report_models.dart';
import 'package:axis_transport_flutter/features/reports/report_screen.dart';
import 'package:axis_transport_flutter/features/staff/presentation/controller_scanner_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

import 'support/layout_audit.dart';

const _state = {
  'code': 'report_required', 'message': 'Voyage raté, report à faire', 'can_report': true, 'fee_fcfa': 1000, 'valid_until': '2027-03-25',
};

class _Api extends ApiClient {
  _Api({this.full = false, this.startError}) : super(store: SessionStore());
  final bool full;
  ApiException? startError;
  final starts = <Map<String, Object?>>[];
  int verifications = 0;
  final read = <int>[];

  @override
  Future<ReportOptions> reportOptions(String ticket, {required bool staff}) async => ReportOptions.fromJson({
    'state': _state,
    'trips': [
      {
        'trip': 7, 'departure_at': '2027-03-12T06:00:00Z', 'available_seats': full ? 0 : 5,
        'controller_seats': staff && full ? [{'id': 1, 'number': '1'}] : <Object>[],
      },
    ],
    'payment_methods': [
      if (staff) {'id': 1, 'label': 'Espèces', 'online': false},
      {'id': 2, 'label': 'Mobile Money', 'online': true},
    ],
  });

  ReportResult _result(String status) => ReportResult.fromJson({
    'id': 9, 'status': status, 'payment_url': '', 'new_departure_at': '2027-03-12T06:00:00Z', 'new_seat': '12',
  });

  @override
  Future<ReportResult> startReport({
    required String ticket, required int trip, required int paymentMethod, required String idempotencyKey,
    required bool staff, int? seat, String payerPhone = '',
  }) async {
    starts.add({'ticket': ticket, 'trip': trip, 'method': paymentMethod, 'key': idempotencyKey, 'seat': seat, 'phone': payerPhone});
    if (startError case final error?) throw error;
    return _result(paymentMethod == 1 ? 'DONE' : 'PENDING');
  }

  @override
  Future<ReportResult> verifyReport(int id, {required bool staff}) async {
    verifications += 1;
    return _result('DONE');
  }

  @override
  Future<List<ClientNotice>> notifications() async => [
    const ClientNotice(id: 4, text: 'Voyage raté : billet TEST', read: false, ticket: 5),
  ];

  @override
  Future<void> readNotification(int id) async => read.add(id);

  @override
  Future<Map<String, dynamic>> validateTicket(String qrToken, {int? expectedTripId}) async => throw ApiException(
    'Voyage raté, report à faire', statusCode: 400, data: {'error': 'Voyage raté, report à faire', ..._state},
  );
}

Widget _app(_Api api, Widget home) => ProviderScope(
  overrides: [apiClientProvider.overrideWithValue(api)],
  child: MaterialApp(theme: AxisTheme.light(), home: home),
);

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  setUpAll(() => initializeDateFormatting('fr_FR'));

  testWidgets('client : paiement en ligne, rien n’est dit fait avant la vérification', (tester) async {
    final api = _Api();
    await tester.pumpWidget(_app(api, const ReportScreen(ticket: '5')));
    await tester.pumpAndSettle();
    expect(find.text('Espèces'), findsNothing);
    await _tap(tester, find.byKey(const Key('report-trip-7')));
    await _tap(tester, find.byKey(const Key('report-submit')));
    expect(find.text('Report effectué'), findsNothing);
    await _tap(tester, find.text('Vérifier le paiement'));
    expect(api.verifications, 1);
    expect(find.text('Report effectué'), findsOneWidget);
  });

  testWidgets('contrôleur : espèces confirmées avant l’envoi', (tester) async {
    final api = _Api();
    await tester.pumpWidget(_app(api, const ReportScreen(ticket: 'AX-TEST', staff: true)));
    await tester.pumpAndSettle();
    await _tap(tester, find.byKey(const Key('report-trip-7')));
    await _tap(tester, find.text('Espèces'));
    await _tap(tester, find.byKey(const Key('report-submit')));
    await _tap(tester, find.text('Non'));
    expect(api.starts, isEmpty);
    await _tap(tester, find.byKey(const Key('report-submit')));
    await _tap(tester, find.text('Oui, reçu'));
    expect(api.starts.single['method'], 1);
    expect(find.text('Report effectué'), findsOneWidget);
  });

  testWidgets('contrôleur : Mobile Money demande le numéro du client', (tester) async {
    final api = _Api();
    await tester.pumpWidget(_app(api, const ReportScreen(ticket: 'AX-TEST', staff: true)));
    await tester.pumpAndSettle();
    await _tap(tester, find.byKey(const Key('report-trip-7')));
    await _tap(tester, find.text('Mobile Money'));
    await _tap(tester, find.byKey(const Key('report-submit')));
    expect(api.starts, isEmpty);
    await tester.enterText(find.byKey(const Key('report-phone')), '90000099');
    await _tap(tester, find.byKey(const Key('report-submit')));
    expect(api.starts.single['phone'], '90000099');
  });

  testWidgets('complet : message, et seul le contrôleur choisit une place d’imprévu', (tester) async {
    await tester.pumpWidget(_app(_Api(full: true), const ReportScreen(ticket: '5')));
    await tester.pumpAndSettle();
    expect(find.text('Plus de place disponible, essayez une autre date'), findsOneWidget);
    await _tap(tester, find.byKey(const Key('report-submit')));
    expect(find.text('Choisissez un départ.'), findsOneWidget);

    await tester.pumpWidget(const SizedBox());
    final api = _Api(full: true);
    await tester.pumpWidget(_app(api, const ReportScreen(ticket: 'AX-TEST', staff: true)));
    await tester.pumpAndSettle();
    await _tap(tester, find.byKey(const Key('report-trip-7')));
    await _tap(tester, find.text('Espèces'));
    await _tap(tester, find.byKey(const Key('report-submit')));
    expect(api.starts, isEmpty);
    await _tap(tester, find.text('Place d’imprévu 1'));
    await _tap(tester, find.byKey(const Key('report-submit')));
    await _tap(tester, find.text('Oui, reçu'));
    expect(api.starts.single['seat'], 1);
  });

  testWidgets('sans réponse du serveur, la même clé est rejouée ; après un refus net, une nouvelle', (tester) async {
    final api = _Api(startError: ApiException('Réseau coupé'));
    await tester.pumpWidget(_app(api, const ReportScreen(ticket: '5')));
    await tester.pumpAndSettle();
    await _tap(tester, find.byKey(const Key('report-trip-7')));
    await _tap(tester, find.byKey(const Key('report-submit')));
    api.startError = ApiException('Refus TEST', statusCode: 400);
    await _tap(tester, find.byKey(const Key('report-submit')));
    await _tap(tester, find.byKey(const Key('report-submit')));
    final keys = [for (final start in api.starts) start['key']];
    expect(keys[0], keys[1]);
    expect(keys[1], isNot(keys[2]));
  });

  testWidgets('scan d’un billet raté : message et « Procéder au report »', (tester) async {
    await tester.pumpWidget(_app(_Api(), const ControllerScannerScreen(enableCamera: false)));
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('main').first);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, 'AX-TEST');
    await tester.tap(find.text('Valider'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Voyage raté, report à faire'), findsWidgets);
    await _tap(tester, find.text('Procéder au report'));
    expect(find.text('Reporter le voyage'), findsOneWidget);
  });

  testWidgets('notifications : lues et ouvrent le report', (tester) async {
    final api = _Api();
    await tester.pumpWidget(_app(api, const NotificationsScreen()));
    await tester.pumpAndSettle();
    await _tap(tester, find.text('Voyage raté : billet TEST'));
    expect(api.read, [4]);
    expect(find.text('Reporter le voyage'), findsOneWidget);
  });

  testWidgets('report : aucun débordement', (tester) async {
    for (final staff in [true, false]) {
      expect(await layoutOverflows(tester, () => _app(_Api(full: true), ReportScreen(ticket: '5', staff: staff))), isEmpty);
    }
  });
}
