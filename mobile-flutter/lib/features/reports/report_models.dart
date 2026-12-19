/// Ce que le serveur dit d'un billet raté ; absent pour tout autre billet.
class ReportState {
  const ReportState({required this.code, required this.message, required this.canReport, required this.feeFcfa, required this.validUntil});

  final String code;
  final String message;
  final bool canReport;
  final num feeFcfa;
  final String validUntil;

  static ReportState? fromJson(Object? json) => json is! Map || json['code'] == null
      ? null
      : ReportState(
          code: '${json['code']}',
          message: '${json['message'] ?? ''}',
          canReport: json['can_report'] == true,
          feeFcfa: json['fee_fcfa'] as num? ?? 0,
          validUntil: '${json['valid_until'] ?? ''}',
        );
}

class ReportSeat {
  const ReportSeat(this.id, this.number);
  final int id;
  final String number;
}

class ReportTrip {
  const ReportTrip({required this.id, required this.departureAt, required this.availableSeats, required this.controllerSeats});

  final int id;
  final DateTime departureAt;
  final int availableSeats;

  /// Places de l'agence (devant) : envoyées par le serveur au personnel seulement.
  final List<ReportSeat> controllerSeats;

  factory ReportTrip.fromJson(Map<String, dynamic> json) => ReportTrip(
    id: json['trip'] as int,
    departureAt: DateTime.parse(json['departure_at'] as String),
    availableSeats: json['available_seats'] as int? ?? 0,
    controllerSeats: [
      for (final seat in (json['controller_seats'] as List? ?? const []).whereType<Map>())
        ReportSeat(seat['id'] as int, '${seat['number']}'),
    ],
  );
}

class ReportMethod {
  const ReportMethod({required this.id, required this.label, required this.online});
  final int id;
  final String label;
  final bool online;
}

class ReportOptions {
  const ReportOptions({required this.state, required this.trips, required this.methods});
  final ReportState state;
  final List<ReportTrip> trips;
  final List<ReportMethod> methods;

  factory ReportOptions.fromJson(Map<String, dynamic> json) => ReportOptions(
    state: ReportState.fromJson(json['state'])!,
    trips: [
      for (final row in (json['trips'] as List? ?? const []).whereType<Map>())
        ReportTrip.fromJson(Map<String, dynamic>.from(row)),
    ],
    methods: [
      for (final row in (json['payment_methods'] as List? ?? const []).whereType<Map>())
        ReportMethod(id: row['id'] as int, label: '${row['label']}', online: row['online'] == true),
    ],
  );
}

class ReportResult {
  const ReportResult({required this.id, required this.status, required this.paymentUrl, required this.newSeat, required this.newDepartureAt});
  final int id;
  final String status;
  final String paymentUrl;
  final String newSeat;
  final DateTime newDepartureAt;

  bool get done => status == 'DONE';
  bool get pending => status == 'PENDING';
  bool get refundDue => status == 'REFUND_DUE';

  factory ReportResult.fromJson(Map<String, dynamic> json) => ReportResult(
    id: json['id'] as int,
    status: '${json['status']}',
    paymentUrl: '${json['payment_url'] ?? ''}',
    newSeat: '${json['new_seat'] ?? ''}',
    newDepartureAt: DateTime.parse(json['new_departure_at'] as String),
  );
}

class ClientNotice {
  const ClientNotice({required this.id, required this.text, required this.read, this.ticket});
  final int id;
  final int? ticket;
  final String text;
  final bool read;

  factory ClientNotice.fromJson(Map<String, dynamic> json) => ClientNotice(
    id: json['id'] as int,
    ticket: json['ticket'] as int?,
    text: '${json['text'] ?? ''}',
    read: json['read'] == true,
  );
}
