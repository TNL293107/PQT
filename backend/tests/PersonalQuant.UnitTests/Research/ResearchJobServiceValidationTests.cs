using PersonalQuant.Application.Research;
using PersonalQuant.Domain.Research;

namespace PersonalQuant.UnitTests.Research;

/// <summary>
/// Verifies the <c>validation</c> kind (sprint 13 phase 2): what is queued for the worker, and
/// that only a pre-registered backtest experiment is validated (ADR-040).
/// </summary>
public sealed partial class ResearchJobServiceTests
{
    private const string ValidatedExperiment = "backtest/c0ffee0123456789/top_quantile";

    [Fact]
    public async Task A_validation_is_queued_with_the_payload_the_worker_reads()
    {
        var harness = new Harness(versions: []);
        harness.Experiments.Hold(Registered(ValidatedExperiment));

        var submission = await harness.Service.SubmitValidationAsync(
            new ValidationRequest(ValidatedExperiment, "pbo"), TestContext.Current.CancellationToken);

        var job = Assert.Single(harness.Jobs.Added);
        Assert.True(submission.Queued, submission.Refusal);
        Assert.Equal("validation", job.Kind);
        AssertSameJson(JobFixture("validation"), job.Payload);
        Assert.Empty(harness.Experiments.Added);
    }

    [Theory]
    [InlineData("oos")]
    [InlineData("walk_forward")]
    [InlineData("perturbation")]
    [InlineData("regime")]
    [InlineData("dsr")]
    public async Task Every_method_of_adr_040_is_queued(string method)
    {
        var harness = new Harness(versions: []);
        harness.Experiments.Hold(Registered(ValidatedExperiment));

        var submission = await harness.Service.SubmitValidationAsync(
            new ValidationRequest(ValidatedExperiment, method), TestContext.Current.CancellationToken);

        Assert.True(submission.Queued, submission.Refusal);
    }

    [Theory]
    // Not a method.
    [InlineData(ValidatedExperiment, "sharpe", true, "not a method")]
    [InlineData(ValidatedExperiment, "PBO", true, "not a method")]
    // Unknown, or never pre-registered.
    [InlineData("backtest/unknown/top_quantile", "pbo", true, "holdout_periods")]
    [InlineData(ValidatedExperiment, "pbo", false, "holdout_periods")]
    // validation/ + the name would pass the 128 characters a name may have.
    [InlineData("", "pbo", true, "at most")]
    public async Task A_validation_the_worker_would_refuse_creates_no_job(
        string experiment, string method, bool registered, string reason)
    {
        var harness = new Harness(versions: []);
        var held = Experiment.Define(ValidatedExperiment, null, Now);

        if (registered)
        {
            held.PreRegister(8, "{}");
        }

        harness.Experiments.Hold(held);

        var submission = await harness.Service.SubmitValidationAsync(
            new ValidationRequest(experiment, method), TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains(reason, submission.Refusal, StringComparison.Ordinal);
        Assert.Empty(harness.Jobs.Added);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
    }

    [Fact]
    public async Task A_name_too_long_for_its_validation_experiment_is_refused()
    {
        var name = "backtest/" + new string('x', Experiment.MaxNameLength - 9);
        var harness = new Harness(versions: []);
        harness.Experiments.Hold(Registered(name));

        var submission = await harness.Service.SubmitValidationAsync(
            new ValidationRequest(name, "pbo"), TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains("at most 128", submission.Refusal, StringComparison.Ordinal);
    }

    [Theory]
    // validation/ + 117 characters is 128, the most a name may have; 118 is one over.
    [InlineData(117, true)]
    [InlineData(118, false)]
    public async Task A_name_is_validated_up_to_exactly_the_longest_name_allowed(int length, bool queued)
    {
        var name = "backtest/" + new string('x', length - 9);
        var harness = new Harness(versions: []);
        harness.Experiments.Hold(Registered(name));

        var submission = await harness.Service.SubmitValidationAsync(
            new ValidationRequest(name, "pbo"), TestContext.Current.CancellationToken);

        Assert.Equal(queued, submission.Queued);
    }

    private static Experiment Registered(string name)
    {
        var experiment = Experiment.Define(name, null, Now);
        experiment.PreRegister(8, "{}");
        return experiment;
    }
}
