/// Place réservée dont la montée n'est pas au départ du bus.
class BoardingRow {
  const BoardingRow({
    required this.seat,
    required this.name,
    required this.city,
    required this.phone,
    required this.emergencyContact,
    required this.checked,
    this.booking,
  });

  final int? booking;
  final String seat;
  final String name;
  final String city;
  final String phone;
  final String emergencyContact;
  final bool checked;

  factory BoardingRow.fromJson(Map<String, dynamic> json) => BoardingRow(
    booking: json['booking'] as int?,
    seat: json['seat'] as String? ?? '',
    name: json['name'] as String? ?? '',
    city: json['city'] as String? ?? '',
    phone: json['phone'] as String? ?? '',
    emergencyContact: json['emergency_contact'] as String? ?? '',
    checked: json['checked'] as bool? ?? false,
  );
}
