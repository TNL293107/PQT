using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using PersonalQuant.Domain.Common;

namespace PersonalQuant.Domain.Research;

/// <summary>Identifies an experiment.</summary>
/// <param name="Value">The underlying identifier.</param>
public readonly record struct ExperimentId(Guid Value)
{
    /// <summary>Creates a new identifier, ordered by creation time.</summary>
    /// <returns>The identifier.</returns>
    public static ExperimentId New() => new(Guid.CreateVersion7());

    /// <inheritdoc />
    public override string ToString() => Value.ToString();
}

/// <summary>
/// A question under investigation, and the family of runs that tried to answer it.
/// </summary>
/// <remarks>
/// <para>
/// The unit <c>trial_count</c> is counted in. A Sharpe ratio of 1.8 from one
/// configuration and the best of three hundred are not the same evidence, and
/// the Deflated Sharpe Ratio and the Probability of Backtest Overfitting both
/// need the number tried (U9). Only a log that holds every run of an experiment
/// — the failures and the discarded variants as much as the one reported —
/// can supply it.
/// </para>
/// <para>
/// Named rather than numbered, because the operator names the question when
/// queuing work, and the same name must land in the same experiment however
/// many times it is used.
/// </para>
/// </remarks>
public sealed partial class Experiment
{
    /// <summary>The longest name accepted.</summary>
    public const int MaxNameLength = 128;

    /// <summary>The longest hypothesis accepted.</summary>
    public const int MaxHypothesisLength = 4000;

    /// <summary>The most holdout periods accepted.</summary>
    public const int MaxHoldoutPeriods = 1000;

    // EF Core materialises through this constructor and sets the properties
    // directly; it is never used by application code.
    private Experiment() => Name = null!;

    private Experiment(ExperimentId id, string name, string? hypothesis, DateTimeOffset createdAtUtc)
    {
        Id = id;
        Name = name;
        Hypothesis = hypothesis;
        CreatedAtUtc = createdAtUtc;
    }

    /// <summary>Gets the experiment's identifier.</summary>
    public ExperimentId Id { get; private set; }

    /// <summary>Gets the experiment's name, unique across experiments.</summary>
    public string Name { get; private set; }

    /// <summary>Gets what the experiment set out to test, when stated.</summary>
    public string? Hypothesis { get; private set; }

    /// <summary>Gets when the experiment was first named.</summary>
    public DateTimeOffset CreatedAtUtc { get; private set; }

    /// <summary>
    /// Gets the periods at the window's end kept out of sample, fixed before the
    /// first trial (ADR-040), or <see langword="null"/> when none was pre-registered.
    /// </summary>
    /// <remarks>A backtest is refused for an experiment without it.</remarks>
    public int? HoldoutPeriods { get; private set; }

    /// <summary>
    /// Gets the parameters fixed before the first trial (ADR-040): the holdout, the
    /// regime lookback and the walk-forward windows, as JSON; <see langword="null"/>
    /// when none were.
    /// </summary>
    public string? PreRegisteredParameters { get; private set; }

    /// <summary>
    /// Fixes the holdout and the pre-registered parameters before any trial (ADR-040).
    /// </summary>
    /// <param name="holdoutPeriods">The holdout, at least 1.</param>
    /// <param name="parameters">
    /// The pre-registered parameters as a JSON object. Its <c>holdout</c> is set to
    /// <paramref name="holdoutPeriods"/> when absent, and must equal it when present, so the
    /// two can never disagree.
    /// </param>
    /// <exception cref="DomainValidationException">A value is not usable.</exception>
    /// <exception cref="DomainStateException">It was already pre-registered.</exception>
    public void PreRegister(int holdoutPeriods, string parameters)
    {
        if (HoldoutPeriods is not null)
        {
            throw new DomainStateException(
                $"Experiment '{Name}' already fixed its holdout; a new holdout is a new experiment.");
        }

        if (holdoutPeriods is < 1 or > MaxHoldoutPeriods)
        {
            throw new DomainValidationException(
                $"A holdout is 1 to {MaxHoldoutPeriods} periods, not {holdoutPeriods}.");
        }

        if (ParseObject(parameters) is not { } registered)
        {
            throw new DomainValidationException("Pre-registered parameters must be a JSON object.");
        }

        if (!registered.TryGetPropertyValue("holdout", out var stated))
        {
            registered["holdout"] = holdoutPeriods;
        }
        else if (stated is not JsonValue value
            || !value.TryGetValue<int>(out var statedPeriods)
            || statedPeriods != holdoutPeriods)
        {
            throw new DomainValidationException(
                $"The parameters' holdout ({stated?.ToJsonString() ?? "null"}) differs from the holdout "
                    + $"fixed ({holdoutPeriods}); state it once.");
        }

        HoldoutPeriods = holdoutPeriods;
        PreRegisteredParameters = registered.ToJsonString();
    }

    private static JsonObject? ParseObject(string text)
    {
        try
        {
            var parsed = JsonNode.Parse(text) as JsonObject;

            // A JsonObject reads its properties lazily: count them here, so a
            // duplicate key is refused now rather than thrown later.
            _ = parsed?.Count;
            return parsed;
        }
        catch (Exception exception) when (exception is JsonException or ArgumentException)
        {
            return null;
        }
    }

    /// <summary>Names a new experiment.</summary>
    /// <param name="name">Lowercase letters, digits, and <c>_ - . /</c>.</param>
    /// <param name="hypothesis">What it tests, or <see langword="null"/>.</param>
    /// <param name="createdAtUtc">When it was named.</param>
    /// <returns>The experiment.</returns>
    /// <exception cref="DomainValidationException">A value is not usable.</exception>
    public static Experiment Define(string name, string? hypothesis, DateTimeOffset createdAtUtc)
    {
        if (string.IsNullOrEmpty(name) || name.Length > MaxNameLength || !NamePattern().IsMatch(name))
        {
            throw new DomainValidationException(
                $"'{name}' is not an experiment name: lowercase letters, digits and _ - . /, "
                    + $"starting with a letter or digit, at most {MaxNameLength} characters.");
        }

        var stated = string.IsNullOrWhiteSpace(hypothesis) ? null : hypothesis.Trim();

        if (stated is { Length: > MaxHypothesisLength })
        {
            throw new DomainValidationException(
                $"A hypothesis may not exceed {MaxHypothesisLength} characters.");
        }

        if (createdAtUtc.Offset != TimeSpan.Zero)
        {
            throw new DomainValidationException(
                $"Timestamps must be UTC, but the offset was {createdAtUtc.Offset}.");
        }

        return new Experiment(ExperimentId.New(), name, stated, createdAtUtc);
    }

    // \z, not $: in .NET $ also matches before a final newline, so a name
    // ending in one would pass here and land in a different experiment.
    [GeneratedRegex(@"^[a-z0-9][a-z0-9_\-./]*\z", RegexOptions.CultureInvariant)]
    private static partial Regex NamePattern();
}
