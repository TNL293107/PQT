using System.Text.Json;

namespace PersonalQuant.Application.Research;

/// <summary>A request to run one ADR-040 method over a backtest experiment's trials.</summary>
/// <param name="Experiment">The backtest experiment, pre-registered with a holdout.</param>
/// <param name="Method">One of <see cref="ResearchJobService.ValidationMethods"/>.</param>
public sealed record ValidationRequest(string Experiment, string Method);

/// <summary>The <c>validation</c> job kind (sprint 13 phase 2).</summary>
internal sealed partial class ResearchJobService
{
    /// <summary>The kind the worker validates under (ADR-040).</summary>
    public const string ValidationKind = "validation";

    /// <summary>
    /// The experiment a validation run is recorded in is the backtest's, with this prefix,
    /// so it never adds to the backtest's trial count.
    /// </summary>
    public const string ValidationPrefix = "validation/";

    /// <summary>Gets the methods the worker runs, one per job (ADR-040).</summary>
    public static IReadOnlyList<string> ValidationMethods { get; } =
        ["oos", "walk_forward", "perturbation", "regime", "dsr", "pbo"];

    /// <inheritdoc />
    public async Task<ResearchJobSubmission> SubmitValidationAsync(
        ValidationRequest request,
        CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(request);

        if (!ValidationMethods.Contains(request.Method, StringComparer.Ordinal))
        {
            return Refuse($"'{request.Method}' is not a method; use {string.Join(", ", ValidationMethods)}.");
        }

        if (string.IsNullOrEmpty(request.Experiment)
            || ValidationPrefix.Length + request.Experiment.Length > Domain.Research.Experiment.MaxNameLength)
        {
            return Refuse(
                $"'{request.Experiment}' cannot be validated: its validation experiment, "
                    + $"'{ValidationPrefix}' + the name, must be at most {Domain.Research.Experiment.MaxNameLength} characters.");
        }

        // The worker refuses the same; refused now, with the reason, rather than queued to fail.
        var experiment = await experiments.FindByNameAsync(request.Experiment, cancellationToken).ConfigureAwait(false);

        if (experiment is not { HoldoutPeriods: not null })
        {
            return Refuse(
                $"Experiment '{request.Experiment}' must exist with holdout_periods set: only a "
                    + "pre-registered backtest experiment has an in-sample window to validate (ADR-040).");
        }

        var payload = JsonSerializer.Serialize(new ValidationPayload(request.Experiment, request.Method), PayloadJson);

        return await QueueAsync(ValidationKind, payload, cancellationToken).ConfigureAwait(false);
    }

    private sealed record ValidationPayload(string Experiment, string Method);
}
