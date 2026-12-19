/// Billet vendu aujourd'hui, tel que le serveur le renvoie (rien n'est recalculé ici).
class SoldTicket {
  const SoldTicket({
    required this.reference,
    required this.route,
    required this.seat,
    required this.passengerName,
    required this.passengerPhone,
    required this.amountFcfa,
    required this.statusDisplay,
    required this.soldAt,
    required this.soldByName,
    required this.publicUrl,
    this.whatsappNumber = '',
    this.id = 0,
    this.payment = '',
    this.canVoid = false,
  });

  final int id;

  /// Moyen de paiement réellement encaissé (« Espèces », Mobile Money…) ; vide si un ancien serveur ne l'envoie pas.
  final String payment;

  /// Vente par erreur encore annulable par cet agent (le serveur redécide).
  final bool canVoid;

  factory SoldTicket.fromJson(Map<String, dynamic> json) => SoldTicket(
    reference: json['reference'] as String? ?? '',
    route: json['route'] as String? ?? '',
    seat: '${json['seat'] ?? ''}',
    passengerName: json['passenger_name'] as String? ?? '',
    passengerPhone: json['passenger_phone'] as String? ?? '',
    amountFcfa: (json['amount_fcfa'] as num?)?.toInt() ?? 0,
    statusDisplay: json['status_display'] as String? ?? '',
    soldAt: DateTime.tryParse(json['sold_at'] as String? ?? '')?.toLocal(),
    soldByName: json['sold_by_name'] as String? ?? '',
    publicUrl: json['public_url'] as String? ?? '',
    whatsappNumber: json['whatsapp_number'] as String? ?? '',
    id: json['id'] as int? ?? 0,
    payment: json['payment'] as String? ?? '',
    canVoid: json['can_void'] as bool? ?? false,
  );

  final String reference;
  final String route;
  final String seat;
  final String passengerName;
  final String passengerPhone;
  final int amountFcfa;
  final String statusDisplay;
  final DateTime? soldAt;
  final String soldByName;
  final String publicUrl;

  /// Numéro WhatsApp calculé par le serveur (phone.py), chiffres seuls avec indicatif ; vide si inconnu.
  final String whatsappNumber;

  String get message {
    final link = publicUrl.isEmpty ? '' : ' : $publicUrl';
    return 'Bonjour $passengerName, voici votre billet AXIS Transport $reference$link';
  }
}

/// Numéro de la discussion WhatsApp : celui du serveur, sinon le numéro du passager déjà au format
/// international (« + » ou « 00 ») ; vide si aucun numéro n'est sûr (aucun indicatif deviné ici).
String whatsappNumberOf(SoldTicket ticket) {
  if (RegExp(r'^\d{8,15}$').hasMatch(ticket.whatsappNumber)) return ticket.whatsappNumber;
  final compact = ticket.passengerPhone.replaceAll(RegExp(r'[\s.\-()]'), '');
  final match = RegExp(r'^(?:\+|00)(\d{8,15})$').firstMatch(compact);
  return match == null ? '' : match.group(1)!;
}

/// Lien WhatsApp du billet : discussion du client ouverte directement, message prérempli.
Uri whatsappTicketUri(SoldTicket ticket) {
  final path = whatsappNumberOf(ticket);
  return Uri.parse('https://wa.me/$path?text=${Uri.encodeComponent(ticket.message)}');
}

/// Montant en francs CFA, espaces fines entre milliers.
String formatFcfa(int amount) {
  final digits = amount.toString();
  final buffer = StringBuffer();
  for (var i = 0; i < digits.length; i++) {
    if (i > 0 && (digits.length - i) % 3 == 0) buffer.write(' ');
    buffer.write(digits[i]);
  }
  return '$buffer FCFA';
}
