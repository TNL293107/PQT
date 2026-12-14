using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;
using PersonalQuant.Application.Abstractions;
using PersonalQuant.Domain.Common;
using PersonalQuant.Domain.Research;

namespace PersonalQuant.Application.Research;

/// <summary>A request to backtest one feature's top quantile on a labelled dataset build (ADR-039).</summary>
/// <param name="DatasetId">The labelled dataset.</param>
/// <param name="Version">The build, or <see langword="null"/> for the latest held when queued.</param>
/// <param name="Feature">The catalogue name of the feature.</param>
/// <param name="TransformVersion">The cross-sectional transform applied first.</param>
/// <param name="Quantiles">Buckets for the top quantile.</param>
/// <param name="Participation">The cap, a fraction of the signal session's volume, above 0 and at most 1.</param>
/// <param name="InitialCapital">The starting cash, in VND.</param>
/// <param name="BuyFee">The buy fee, a fraction of notional.</param>
/// <param name="SellFee">The sell fee, a fraction of notional.</param>
/// <param name="SellTax">The sell tax, a fraction of notional.</param>
/// <param name="Spread">The spread, a fraction of notional.</param>
/// <param name="Slippage">Slippage on each leg, a fraction of notional.</param>
/// <param name="Exclude">
/// Tickers left out of the universe, for a drop-one-name perturbation (ADR-040 Â§3); none when
/// <see langword="null"/>.
/// </param>
public sealed record BacktestRequest(
    string DatasetId,
    int? Version = null,
    string Feature = "",
    string TransformVersion = "",
    int Quantiles = 5,
    decimal Participation = 0m,
    decimal InitialCapital = 0m,
    decimal BuyFee = 0m,
    decimal SellFee = 0m,
    decimal SellTax = 0m,
    decimal Spread = 0m,
    decimal Slippage = 0m,
    IReadOnlyList<string>? Exclude = null)
{
    /// <inheritdoc />
    public bool Equals(BacktestRequest? other) =>
        other is not null
        && DatasetId == other.DatasetId
        && Version == other.Version
        && Feature == other.Feature
        && TransformVersion == other.TransformVersion
        && Quantiles == other.Quantiles
        && Participation == other.Participation
        && InitialCapital == other.InitialCapital
        && BuyFee == other.BuyFee
        && SellFee == other.SellFee
        && SellTax == other.SellTax
        && Spread == other.Spread
        && Slippage == other.Slippage
        && (Exclude ?? []).SequenceEqual(other.Exclude ?? []);

    /// <inheritdoc />
    public override int GetHashCode() =>
        HashCode.Combine(DatasetId, Version, Feature, TransformVersion, Quantiles, Participation, InitialCapital);
}

/// <summary>What became of a pre-registration.</summary>
/// <param name="Experiment">The registered experiment, or <see langword="null"/> when refused.</param>
/// <param name="Refusal">Why it was refused, or <see langword="null"/>.</param>
public sealed record ExperimentRegistration(Experiment? Experiment, string? Refusal);

/// <summary>The <c>backtest</c> job kind (sprint 12 phase 2).</summary>
internal sealed partial class ResearchJobService
{
    /// <summary>The kind the worker backtests under (ADR-039).</summary>
    public const string BacktestKind = "backtest";

    /// <summary>The portfolio constructor v1 backtests, as the worker's experiment names it.</summary>
    public const string BacktestConstructor = "top_quantile";

    /// <inheritdoc />
    public async Task<ResearchJobSubmission> SubmitBacktestAsync(
        BacktestRequest request,
        CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(request);

        // First: the experiment name is built from it.
        if (string.IsNullOrEmpty(request.DatasetId) || !DatasetIdPattern().IsMatch(request.DatasetId))
        {
            return Refuse($"'{request.DatasetId}' is not a dataset id.");
        }

        if (string.IsNullOrWhiteSpace(request.Feature)
            || request.Feature.Length > MaxFeatureNameLength
            || !FeatureNamePattern().IsMatch(request.Feature))
        {
            return Refuse($"'{request.Feature}' is not a feature name.");
        }

        if (request.Quantiles is < 1 or > MaxQuantiles)
        {
            return Refuse($"Quantiles must be between 1 and {MaxQuantiles}, not {request.Quantiles}.");
        }

        if (request.Participation is <= 0m or > 1m)
        {
            return Refuse(
                "participation must be a fraction of volume above 0 and at most 1, not "
                    + $"{request.Participation.ToString(CultureInfo.InvariantCulture)}.");
        }

        if (request.InitialCapital <= 0m)
        {
            return Refuse("initial_capital must be a positive amount of VND.");
        }

        foreach (var (field, fee) in new[]
            {
                ("buy_fee", request.BuyFee), ("sell_fee", request.SellFee), ("sell_tax", request.SellTax),
                ("spread", request.Spread), ("slippage", request.Slippage),
            })
        {
            if (fee is < 0m or >= 1m)
            {
                return Refuse(
                    $"{field} must be a fraction of notional from 0 to under 1, not {fee.ToString(CultureInfo.InvariantCulture)}.");
            }
        }

        var exclude = request.Exclude ?? [];

        if (exclude.FirstOrDefault(ticker => ticker is null || !TickerPattern().IsMatch(ticker)) is { } bad)
        {
            return Refuse($"'{bad}' is not a ticker: upper-case letters and digits, at most 16.");
        }

        if (exclude.Distinct(StringComparer.Ordinal).Count() != exclude.Count)
        {
            return Refuse("--exclude names a ticker twice.");
        }

        // The worker records a top-quantile backtest of a dataset under this one
        // experiment (ADR-039 rule 10), so it is the one judged here.
        var experimentName = $"{BacktestKind}/{request.DatasetId}/{BacktestConstructor}";

        // ADR-040: the holdout is fixed before the first trial. Checked before
        // anything else is prepared, so a refusal never stages an experiment;
        // refused now, with the reason, rather than queued for the worker to refuse.
        var experiment = await experiments.FindByNameAsync(experimentName, cancellationToken).ConfigureAwait(false);

        if (experiment is not { HoldoutPeriods: not null })
        {
            return Refuse(
                $"Experiment '{experimentName}' must exist with holdout_periods set before its first "
                    + "backtest trial (ADR-040). Pre-register it first.");
        }

        // The experiment exists, so this only checks the dataset, build and transform.
        var prepared = await PrepareLabelledAsync(
                request.DatasetId, request.Version, request.TransformVersion, experimentName, hypothesis: null,
                BacktestKind, recordedSuffix: null, cancellationToken)
            .ConfigureAwait(false);

        if (prepared.Refusal is { } refusal)
        {
            return Refuse(refusal);
        }

        var payload = JsonSerializer.Serialize(
            new BacktestPayload(
                request.DatasetId,
                prepared.Version,
                request.Feature,
                request.TransformVersion,
                request.Quantiles,
                request.Participation,
                request.InitialCapital.ToString(CultureInfo.InvariantCulture),
                [.. exclude.Order(StringComparer.Ordinal)],
                request.BuyFee,
                request.SellFee,
                request.SellTax,
                request.Spread,
                request.Slippage,
                prepared.Experiment),
            PayloadJson);

        return await QueueAsync(BacktestKind, payload, cancellationToken).ConfigureAwait(false);
    }

    /// <inheritdoc />
    public async Task<ExperimentRegistration> RegisterExperimentAsync(
        string name,
        int holdoutPeriods,
        string parameters,
        CancellationToken cancellationToken = default)
    {
        var experiment = await experiments.FindByNameAsync(name, cancellationToken).ConfigureAwait(false);
        var isNew = experiment is null;

        // ADR-040: the holdout is fixed before the first trial, so an experiment
        // that already ran one cannot take one now.
        if (experiment is { HoldoutPeriods: null }
            && (await runs.ListRecentAsync(name, 1, cancellationToken).ConfigureAwait(false)).Count > 0)
        {
            return new ExperimentRegistration(
                null,
                $"Experiment '{name}' already has runs; a holdout fixed after a trial is not "
                    + "pre-registered (ADR-040). Register a new experiment.");
        }

        // The domain holds every rule: the name, the 1..1000 range, a JSON
        // object, and a holdout fixed once.
        try
        {
            experiment ??= Experiment.Define(name, hypothesis: null, clock.UtcNow);
            experiment.PreRegister(holdoutPeriods, parameters);
        }
        catch (DomainException exception)
        {
            return new ExperimentRegistration(null, exception.Message);
        }

        if (isNew)
        {
            experiments.Add(experiment);
        }

        try
        {
            await unitOfWork.SaveChangesAsync(cancellationToken).ConfigureAwait(false);
        }
        catch (UniqueConstraintException)
        {
            // Another registration of the same name committed first.
            return new ExperimentRegistration(
                null, $"Experiment '{name}' was registered by a concurrent request; its holdout is the one that request fixed.");
        }

        return new ExperimentRegistration(experiment, null);
    }

    // Capital as a decimal string: a large VND figure never passes through a
    // binary float on the worker side.
    [GeneratedRegex("^[A-Z0-9]{1,16}$", RegexOptions.CultureInvariant)]
    private static partial Regex TickerPattern();

    private sealed record BacktestPayload(
        string DatasetId,
        int DatasetVersion,
        string Feature,
        string TransformVersion,
        int Quantiles,
        decimal Participation,
        string InitialCapital,
        IReadOnlyList<string> Exclude,
        decimal BuyFee,
        decimal SellFee,
        decimal SellTax,
        decimal Spread,
        decimal Slippage,
        string Experiment);
}
