import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/benin_time.dart';
import '../../core/formatters.dart';
import '../../core/phone_rules.dart';
import '../../core/session.dart';
import '../../core/theme/axis_spacing.dart';
import '../../core/widgets/system_insets.dart';
import '../../shared/payment_link.dart';
import 'package:intl/intl.dart';
import 'report_models.dart';

/// Report d'un billet raté, par le client (paiement en ligne) ou le contrôleur (espèces ou Mobile Money).
/// Départs, places, montant et issue viennent du serveur.
class ReportScreen extends ConsumerStatefulWidget {
  const ReportScreen({super.key, required this.ticket, this.staff = false});

  /// Référence, numéro ou code QR du billet.
  final String ticket;
  final bool staff;

  @override
  ConsumerState<ReportScreen> createState() => _ReportScreenState();
}

class _ReportScreenState extends ConsumerState<ReportScreen> {
  final _phone = TextEditingController();
  ReportOptions? _options;
  ReportResult? _result;
  ReportTrip? _trip;
  int? _seat;
  ReportMethod? _method;
  String? _message;
  bool _busy = false;
  String _key = _newKey();

  static String _newKey() {
    final random = Random.secure();
    return List.generate(32, (_) => random.nextInt(16).toRadixString(16)).join();
  }

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _phone.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final options = await ref.read(apiClientProvider).reportOptions(widget.ticket, staff: widget.staff);
      if (!mounted) return;
      setState(() {
        _options = options;
        _method = options.methods.length == 1 ? options.methods.single : null;
      });
    } catch (error) {
      if (mounted) setState(() => _message = '$error');
    }
  }

  Future<void> _start() async {
    final trip = _trip, method = _method, options = _options;
    if (_busy || options == null) return;
    if (trip == null) return setState(() => _message = 'Choisissez un départ.');
    if (method == null) return setState(() => _message = 'Choisissez le paiement.');
    if (trip.availableSeats <= 0 && _seat == null) {
      return setState(() => _message = 'Plus de place disponible, essayez une autre date');
    }
    if (widget.staff && method.online && !isPlausiblePhone(_phone.text)) {
      return setState(() => _message = 'Saisissez le numéro Mobile Money du client.');
    }
    if (!method.online) {
      final received = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Espèces reçues ?'),
          content: Text('Confirmez avoir reçu ${formatMoney(options.state.feeFcfa, 'FCFA')} du passager.'),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Non')),
            FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Oui, reçu')),
          ],
        ),
      );
      if (received != true || !mounted) return;
    }
    await _run(() => ref.read(apiClientProvider).startReport(
      ticket: widget.ticket,
      trip: trip.id,
      paymentMethod: method.id,
      idempotencyKey: _key,
      seat: _seat,
      payerPhone: _phone.text.trim(),
      staff: widget.staff,
    ));
    final url = _result?.paymentUrl ?? '';
    if (_result?.pending == true && url.isNotEmpty) await openPaymentPage(Uri.parse(url));
  }

  Future<void> _verify() => _run(
    () => ref.read(apiClientProvider).verifyReport(_result!.id, staff: widget.staff),
  );

  Future<void> _run(Future<ReportResult> Function() action) async {
    setState(() { _busy = true; _message = null; });
    try {
      final result = await action();
      if (mounted) setState(() => _result = result);
    } catch (error) {
      // Refus net : nouvelle clé ; sans réponse, la même clé reprend la même demande sans double paiement.
      final status = (error is Exception) ? _statusOf(error) : null;
      if (status != null && status < 500 && _result == null) _key = _newKey();
      if (mounted) setState(() => _message = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  int? _statusOf(Object error) {
    try {
      return (error as dynamic).statusCode as int?;
    } catch (_) {
      return null;
    }
  }

  String _day(DateTime at) => DateFormat("EEE d MMM 'à' HH:mm", 'fr_FR').format(at.toUtc().add(beninOffset));

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final options = _options, result = _result;
    return Scaffold(
      appBar: AppBar(title: const Text('Reporter le voyage')),
      body: ListView(
        padding: withSystemInsets(context, const EdgeInsets.all(AxisSpacing.s16), bottom: true),
        children: [
          if (options == null && _message == null) const Center(child: CircularProgressIndicator()),
          if (result != null && result.done) ...[
            Text('Report effectué', style: theme.textTheme.titleLarge),
            Text('${_day(result.newDepartureAt)} · siège ${result.newSeat}'),
            const SizedBox(height: AxisSpacing.s12),
            FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('Terminé')),
          ] else if (result != null && result.refundDue) ...[
            const Text('Paiement reçu, mais le report n’a pas pu être fait. Contactez l’agence.'),
          ] else if (result != null) ...[
            const Text('En attente du paiement Mobile Money.'),
            const SizedBox(height: AxisSpacing.s12),
            FilledButton(onPressed: _busy ? null : _verify, child: Text(_busy ? 'Vérification…' : 'Vérifier le paiement')),
            if (result.paymentUrl.isNotEmpty)
              TextButton(
                onPressed: () => openPaymentPage(Uri.parse(result.paymentUrl)),
                child: const Text('Ouvrir la page de paiement'),
              ),
          ] else if (options != null) ...[
            Text(options.state.message, style: theme.textTheme.titleMedium),
            Text('Frais de report : ${formatMoney(options.state.feeFcfa, 'FCFA')}'),
            const SizedBox(height: AxisSpacing.s12),
            if (options.trips.isEmpty) const Text('Aucun départ possible dans la durée de validité du billet.'),
            for (final trip in options.trips) ...[
              Card(
                color: _trip?.id == trip.id ? theme.colorScheme.primaryContainer : null,
                child: ListTile(
                  key: Key('report-trip-${trip.id}'),
                  enabled: trip.availableSeats > 0 || trip.controllerSeats.isNotEmpty,
                  title: Text(_day(trip.departureAt)),
                  subtitle: Text(
                    trip.availableSeats > 0
                        ? '${trip.availableSeats} place${trip.availableSeats > 1 ? 's' : ''}'
                        : 'Plus de place disponible, essayez une autre date',
                  ),
                  onTap: () => setState(() { _trip = trip; _seat = null; }),
                ),
              ),
              if (_trip?.id == trip.id && trip.controllerSeats.isNotEmpty)
                Wrap(
                  spacing: AxisSpacing.s8,
                  children: [
                    for (final seat in trip.controllerSeats)
                      ChoiceChip(
                        label: Text('Place de l’agence ${seat.number}'),
                        selected: _seat == seat.id,
                        onSelected: (on) => setState(() => _seat = on ? seat.id : null),
                      ),
                  ],
                ),
            ],
            const SizedBox(height: AxisSpacing.s12),
            Wrap(
              spacing: AxisSpacing.s8,
              children: [
                for (final method in options.methods)
                  ChoiceChip(
                    label: Text(method.label),
                    selected: _method?.id == method.id,
                    onSelected: (_) => setState(() => _method = method),
                  ),
              ],
            ),
            if (widget.staff && _method?.online == true)
              TextField(
                key: const Key('report-phone'),
                controller: _phone,
                keyboardType: TextInputType.phone,
                decoration: const InputDecoration(labelText: 'Numéro Mobile Money du client'),
              ),
            const SizedBox(height: AxisSpacing.s12),
            FilledButton(
              key: const Key('report-submit'),
              onPressed: _busy || options.trips.isEmpty ? null : _start,
              child: Text(_busy ? 'Patientez…' : 'Reporter (${formatMoney(options.state.feeFcfa, 'FCFA')})'),
            ),
          ],
          if (_message != null)
            Padding(
              padding: const EdgeInsets.only(top: AxisSpacing.s12),
              child: Text(_message!, style: TextStyle(color: theme.colorScheme.error)),
            ),
        ],
      ),
    );
  }
}
