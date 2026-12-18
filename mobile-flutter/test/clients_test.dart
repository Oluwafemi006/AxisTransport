import 'package:flutter_test/flutter_test.dart';
import 'package:axis_transport_flutter/features/clients/clients_screen.dart';

void main() {
  test('numéro lisible par paires', () {
    expect(spacedPhone('0197022606'), '01 97 02 26 06');
  });

  test('lien WhatsApp : indicatif 229 ajouté, message prêt', () {
    final uri = whatsappThanksUri('0197022606', 'TEST Koffi');
    expect(uri.host, 'wa.me');
    expect(uri.path, '/2290197022606');
    expect(uri.queryParameters['text'], contains('TEST Koffi'));
  });
}
