import 'package:axis_transport_flutter/core/models.dart';
import 'package:axis_transport_flutter/core/phone_rules.dart';
import 'package:flutter_test/flutter_test.dart';

Map<String, dynamic> _trip(Object? sale) => {
  'id': 1,
  'route_detail': {'id': 1, 'label': 'TEST'},
  'departure_at': '2027-03-10T06:00:00Z',
  'online_sale': sale,
};

void main() {
  test('achat en ligne : la décision et les messages viennent du serveur', () {
    final refused = Trip.fromJson(_trip({'allowed': false, 'message': 'TEST refus', 'notice': ''}));
    expect(refused.onlineAllowed, isFalse);
    expect(refused.onlineMessage, 'TEST refus');
    final open = Trip.fromJson(_trip({'allowed': true, 'message': '', 'notice': 'TEST appel'}));
    expect(open.onlineAllowed, isTrue);
    expect(open.onlineNotice, 'TEST appel');
    expect(Trip.fromJson(_trip(null)).onlineAllowed, isNull);
  });

  test('contact d’urgence : même forme que le serveur', () {
    expect(isPlausiblePhone('+229 90 00 00 98'), isTrue);
    for (final value in [null, '', 'abc', '12345', '1234567890123456']) {
      expect(isPlausiblePhone(value), isFalse, reason: '$value');
    }
  });
}
