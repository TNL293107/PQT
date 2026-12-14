using PersonalQuant.Application.Datasets;
using PersonalQuant.Application.Research;
using PersonalQuant.Domain.Research;
using PersonalQuant.UnitTests.MarketData.Fakes;

namespace PersonalQuant.UnitTests.Research;

/// <summary>
/// Verifies what is queued for the quant worker, and what is refused before it gets there.
/// </summary>
public sealed partial class ResearchJobServiceTests
{
    private const string DatasetId = "3856e4ce77841c1a";

    private static readonly DateTimeOffset Now = new(2026, 10, 11, 4, 0, 0, TimeSpan.Zero);

    [Fact]
    public async Task A_run_over_an_exported_dataset_is_queued_with_a_snake_case_payload()
    {
        // The payload is read by Python under these names; the latest build is
        // left for the worker to resolve when it runs, so no version is written.
        var harness = new Harness(versions: [1, 2, 3]);

        var submission = await harness.Service.SubmitMomentumSliceAsync(
            new MomentumSliceRequest(DatasetId), TestContext.Current.CancellationToken);

        var job = Assert.Single(harness.Jobs.Added);
        Assert.True(submission.Queued);
        Assert.Equal("momentum_slice", job.Kind);
        Assert.Equal(
            "{\"dataset_id\":\"3856e4ce77841c1a\",\"quantiles\":10,\"rebalance_every\":21,"
                + "\"experiment\":\"momentum_slice\"}",
            job.Payload);
        Assert.Equal(Now, job.CreatedAtUtc);
        Assert.Equal(1, harness.UnitOfWork.SaveCount);
    }

    [Fact]
    public async Task A_named_build_is_carried_in_the_payload()
    {
        var harness = new Harness(versions: [1, 2, 3]);

        await harness.Service.SubmitMomentumSliceAsync(
            new MomentumSliceRequest(DatasetId, Version: 2, Quantiles: 5, RebalanceEvery: 10),
            TestContext.Current.CancellationToken);

        Assert.Equal(
            "{\"dataset_id\":\"3856e4ce77841c1a\",\"version\":2,\"quantiles\":5,\"rebalance_every\":10,"
                + "\"experiment\":\"momentum_slice\"}",
            Assert.Single(harness.Jobs.Added).Payload);
    }

    [Fact]
    public async Task A_dataset_that_was_never_exported_is_refused_now_rather_than_failed_later()
    {
        var harness = new Harness(versions: []);

        var submission = await harness.Service.SubmitMomentumSliceAsync(
            new MomentumSliceRequest(DatasetId), TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains("Export it first", submission.Refusal, StringComparison.Ordinal);
        Assert.Empty(harness.Jobs.Added);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
    }

    [Fact]
    public async Task A_build_that_does_not_exist_is_refused_naming_the_ones_that_do()
    {
        var harness = new Harness(versions: [1, 3]);

        var submission = await harness.Service.SubmitMomentumSliceAsync(
            new MomentumSliceRequest(DatasetId, Version: 2), TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains("v1, v3", submission.Refusal, StringComparison.Ordinal);
    }

    [Theory]
    [InlineData("../escape", 10, 21)]
    [InlineData("3856E4CE77841C1A", 10, 21)]
    [InlineData(DatasetId, 0, 21)]
    [InlineData(DatasetId, 101, 21)]
    [InlineData(DatasetId, 10, 0)]
    [InlineData(DatasetId, 10, 253)]
    public async Task Parameters_the_worker_would_refuse_are_refused_here(
        string datasetId,
        int quantiles,
        int rebalanceEvery)
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitMomentumSliceAsync(
            new MomentumSliceRequest(datasetId, null, quantiles, rebalanceEvery),
            TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Empty(harness.Jobs.Added);
    }

    [Fact]
    public async Task A_named_experiment_is_created_with_its_hypothesis_and_carried_in_the_payload()
    {
        var harness = new Harness(versions: [1]);

        await harness.Service.SubmitMomentumSliceAsync(
            new MomentumSliceRequest(DatasetId, Experiment: "momentum-vn30", Hypothesis: "12-1 ranks VN30"),
            TestContext.Current.CancellationToken);

        var experiment = Assert.Single(harness.Experiments.Added);
        Assert.Equal("momentum-vn30", experiment.Name);
        Assert.Equal("12-1 ranks VN30", experiment.Hypothesis);
        Assert.Contains("\"experiment\":\"momentum-vn30\"", Assert.Single(harness.Jobs.Added).Payload, StringComparison.Ordinal);
    }

    [Fact]
    public async Task An_existing_experiment_is_reused_rather_than_duplicated()
    {
        var harness = new Harness(versions: [1]);
        harness.Experiments.Hold(Experiment.Define("momentum-vn30", "12-1 ranks VN30", Now));

        var submission = await harness.Service.SubmitMomentumSliceAsync(
            new MomentumSliceRequest(DatasetId, Experiment: "momentum-vn30"), TestContext.Current.CancellationToken);

        Assert.True(submission.Queued);
        Assert.Empty(harness.Experiments.Added);
    }

    [Fact]
    public async Task A_different_hypothesis_for_an_existing_experiment_is_refused()
    {
        // The trial count would otherwise answer a question nobody asked.
        var harness = new Harness(versions: [1]);
        harness.Experiments.Hold(Experiment.Define("momentum-vn30", "12-1 ranks VN30", Now));

        var submission = await harness.Service.SubmitMomentumSliceAsync(
            new MomentumSliceRequest(DatasetId, Experiment: "momentum-vn30", Hypothesis: "something else"),
            TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains("new experiment", submission.Refusal, StringComparison.Ordinal);
    }

    [Fact]
    public async Task An_unusable_experiment_name_is_refused()
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitMomentumSliceAsync(
            new MomentumSliceRequest(DatasetId, Experiment: "Momentum VN30"), TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Empty(harness.Jobs.Added);
    }

    [Fact]
    public async Task A_run_that_was_never_recorded_cannot_be_reproduced()
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitReproductionAsync(
            Guid.NewGuid(), TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains("No research run", submission.Refusal, StringComparison.Ordinal);
    }

    // --- Sprint 11.5 acceptance (QA + QC, written before the code) -----------
    //
    // quant/tests/fixtures/jobs/<kind>.json is the one payload per kind. These
    // tests pin the backend to writing exactly it; quant/tests/test_queue_acceptance.py
    // pins the worker to accepting exactly it. Unlike the momentum slice, the
    // worker requires dataset_version, so the backend resolves "latest" itself.

    [Fact]
    public async Task A_factor_evaluation_is_queued_with_the_payload_the_worker_reads()
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitFactorEvaluationAsync(
            new FactorEvaluationRequest(
                "fedcba9876543210",
                Feature: "momentum_3_0",
                TransformVersion: "raw",
                Quantiles: 5,
                DecayHorizons: [3, 6],
                Experiment: "acceptance"),
            TestContext.Current.CancellationToken);

        var job = Assert.Single(harness.Jobs.Added);
        Assert.True(submission.Queued, submission.Refusal);
        Assert.Equal("factor_evaluation", job.Kind);
        AssertSameJson(JobFixture("factor_evaluation"), job.Payload);
        Assert.Equal(1, harness.UnitOfWork.SaveCount);
    }

    [Fact]
    public async Task A_factor_correlation_is_queued_with_the_payload_the_worker_reads()
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitFactorCorrelationAsync(
            new FactorCorrelationRequest("fedcba9876543210", TransformVersion: "raw", Experiment: "acceptance"),
            TestContext.Current.CancellationToken);

        var job = Assert.Single(harness.Jobs.Added);
        Assert.True(submission.Queued, submission.Refusal);
        Assert.Equal("factor_correlation", job.Kind);
        AssertSameJson(JobFixture("factor_correlation"), job.Payload);
    }

    [Theory]
    [InlineData("", "raw", "feature")]
    [InlineData("momentum_3_0", "zz-9", "transform")]
    public async Task A_factor_evaluation_the_worker_would_refuse_creates_no_job(
        string feature, string transform, string named)
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitFactorEvaluationAsync(
            new FactorEvaluationRequest(
                "fedcba9876543210", Feature: feature, TransformVersion: transform, Quantiles: 5, DecayHorizons: [3]),
            TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains(named, submission.Refusal, StringComparison.OrdinalIgnoreCase);
        Assert.Empty(harness.Jobs.Added);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
    }

    [Fact]
    public async Task A_factor_evaluation_over_a_dataset_with_no_build_creates_no_job()
    {
        var harness = new Harness(versions: []);

        var submission = await harness.Service.SubmitFactorEvaluationAsync(
            new FactorEvaluationRequest(
                "fedcba9876543210", Feature: "momentum_3_0", TransformVersion: "raw", Quantiles: 5, DecayHorizons: [3]),
            TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Empty(harness.Jobs.Added);
    }

    // --- The calibration job kind (sprint 11.1, ADR-037 §5): QA + QC, before the code ---

    [Fact]
    public async Task A_calibration_is_queued_with_the_payload_the_worker_reads()
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitCalibrationAsync(
            new CalibrationRequest(
                "0a1b2c3d4e5f6a7b",
                Feature: "momentum_3_0",
                TransformVersion: "raw",
                Quantiles: 3,
                CostModelVersion: "v1",
                BuyFee: 0.0015m,
                SellFee: 0.0016m,
                SellTax: 0.001m,
                Spread: 0.0012m,
                Slippage: 0.0007m,
                Experiment: "acceptance"),
            TestContext.Current.CancellationToken);

        var job = Assert.Single(harness.Jobs.Added);
        Assert.True(submission.Queued, submission.Refusal);
        Assert.Equal("calibration", job.Kind);
        AssertSameJson(JobFixture("calibration"), job.Payload);
        Assert.Equal(1, harness.UnitOfWork.SaveCount);
    }

    [Theory]
    [InlineData("", "raw", "cal-1", "0.0015", "feature")]
    [InlineData("momentum_3_0", "zz-9", "cal-1", "0.0015", "transform")]
    [InlineData("momentum_3_0", "raw", "cal-9", "0.0015", "calibration")]
    [InlineData("momentum_3_0", "raw", "cal-1", "-0.001", "buy_fee")]
    [InlineData("momentum_3_0", "raw", "cal-1", "1", "buy_fee")]
    public async Task A_calibration_the_worker_would_refuse_creates_no_job(
        string feature, string transform, string calibrationVersion, string buyFee, string named)
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitCalibrationAsync(
            new CalibrationRequest(
                "0a1b2c3d4e5f6a7b",
                Feature: feature,
                TransformVersion: transform,
                Quantiles: 3,
                CalibrationVersion: calibrationVersion,
                CostModelVersion: "v1",
                BuyFee: decimal.Parse(buyFee, System.Globalization.CultureInfo.InvariantCulture),
                SellFee: 0.0015m,
                SellTax: 0.001m,
                Spread: 0.001m,
                Slippage: 0m),
            TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains(named, submission.Refusal, StringComparison.OrdinalIgnoreCase);
        Assert.Empty(harness.Jobs.Added);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
    }

    [Fact]
    public async Task A_calibration_over_a_dataset_with_no_build_creates_no_job()
    {
        var harness = new Harness(versions: []);

        var submission = await harness.Service.SubmitCalibrationAsync(
            new CalibrationRequest(
                "0a1b2c3d4e5f6a7b", Feature: "momentum_3_0", TransformVersion: "raw", Quantiles: 3,
                CostModelVersion: "v1", BuyFee: 0.0015m, SellFee: 0.0015m, SellTax: 0.001m, Spread: 0.001m,
                Slippage: 0m),
            TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Empty(harness.Jobs.Added);
    }

    // --- PR #21 review (Tester + Audit), QA + QC acceptance before the fix -------------
    //
    // MEDIUM-1: the worker records a calibration run under "<experiment>-calibration"
    // (quant/src/personal_quant/worker/handlers.py, `recorded_under`: the suffix is
    // added unless the name already ends with it), and insert_run creates that
    // experiment with no hypothesis. The hypothesis must be staged on that same
    // experiment, and compared against it. These tests derive the run's
    // experiment from the payload with the worker's own rule, so either fix
    // (stage "<X>-calibration", or send it in the payload) passes.

    private const string CalibrationSuffix = "-calibration";

    private const string CalibrationKindName = "calibration";

    [Fact]
    public async Task A_calibration_hypothesis_is_on_the_experiment_its_run_is_recorded_under()
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitCalibrationAsync(
            Calibration(experiment: "phase-7", hypothesis: "Momentum quantiles carry a positive expected value."),
            TestContext.Current.CancellationToken);

        Assert.True(submission.Queued, submission.Refusal);
        var staged = Assert.Single(harness.Experiments.Added);
        Assert.Equal(RecordedUnder(submission), staged.Name);
        Assert.Equal("Momentum quantiles carry a positive expected value.", staged.Hypothesis);
    }

    [Fact]
    public async Task A_calibration_hypothesis_is_not_judged_against_the_evaluation_experiment()
    {
        // "phase-7" is the evaluation experiment, with its own hypothesis. The
        // calibration run goes to "phase-7-calibration", which does not exist
        // yet: a new hypothesis for it is not "a different one" for phase-7.
        var harness = new Harness(versions: [1]);
        harness.Experiments.Hold(Experiment.Define("phase-7", "Momentum ranks next-month returns.", Now));

        var submission = await harness.Service.SubmitCalibrationAsync(
            Calibration(experiment: "phase-7", hypothesis: "Momentum quantiles carry a positive expected value."),
            TestContext.Current.CancellationToken);

        Assert.True(submission.Queued, submission.Refusal);
        var recordedUnder = RecordedUnder(submission);
        Assert.Equal(
            "Momentum quantiles carry a positive expected value.",
            Assert.Single(harness.Experiments.Added, experiment => experiment.Name == recordedUnder).Hypothesis);
    }

    [Fact]
    public async Task A_different_hypothesis_for_the_calibration_experiment_is_refused()
    {
        var harness = new Harness(versions: [1]);
        harness.Experiments.Hold(Experiment.Define("phase-7" + CalibrationSuffix, "The first calibration hypothesis.", Now));

        var submission = await harness.Service.SubmitCalibrationAsync(
            Calibration(experiment: "phase-7", hypothesis: "A second, different hypothesis."),
            TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains("hypothesis", submission.Refusal, StringComparison.OrdinalIgnoreCase);
        Assert.Empty(harness.Jobs.Added);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
    }

    [Fact]
    public async Task The_same_hypothesis_for_an_existing_calibration_experiment_is_queued()
    {
        // Guard: restating the hypothesis the run's experiment already holds is
        // not a new experiment, and nothing is staged twice.
        var harness = new Harness(versions: [1]);
        harness.Experiments.Hold(Experiment.Define("phase-7" + CalibrationSuffix, "The first calibration hypothesis.", Now));

        var submission = await harness.Service.SubmitCalibrationAsync(
            Calibration(experiment: "phase-7", hypothesis: "The first calibration hypothesis."),
            TestContext.Current.CancellationToken);

        Assert.True(submission.Queued, submission.Refusal);
        Assert.DoesNotContain(harness.Experiments.Added, experiment => experiment.Name == "phase-7" + CalibrationSuffix);
    }

    [Fact]
    public async Task Without_an_experiment_no_empty_calibration_experiment_is_created()
    {
        // With no --experiment the name defaults to the job kind, "calibration",
        // and the worker records the run under "calibration-calibration". An
        // experiment named plain "calibration" would never hold a run.
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitCalibrationAsync(
            Calibration(experiment: null, hypothesis: null),
            TestContext.Current.CancellationToken);

        Assert.True(submission.Queued, submission.Refusal);
        var recordedUnder = RecordedUnder(submission);
        Assert.DoesNotContain(harness.Experiments.Added, experiment => experiment.Name == CalibrationKindName);
        Assert.All(harness.Experiments.Added, experiment => Assert.Equal(recordedUnder, experiment.Name));
    }

    // Dev's re-review of 318afaa (L2-L4): names pinned literally, not through the
    // worker's rule, so a mutant of that rule cannot pass.

    [Fact]
    public async Task A_calibration_experiment_already_ending_in_the_suffix_is_staged_as_typed()
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitCalibrationAsync(
            Calibration(experiment: "x-calibration", hypothesis: "Quantiles carry a positive expected value."),
            TestContext.Current.CancellationToken);

        Assert.True(submission.Queued, submission.Refusal);
        Assert.Equal("x-calibration", Assert.Single(harness.Experiments.Added).Name);
    }

    [Fact]
    public async Task A_factor_evaluation_experiment_is_staged_as_typed_with_no_suffix()
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitFactorEvaluationAsync(
            new FactorEvaluationRequest(
                "fedcba9876543210", Feature: "momentum_3_0", TransformVersion: "raw", Quantiles: 5,
                DecayHorizons: [3], Experiment: "acceptance"),
            TestContext.Current.CancellationToken);

        Assert.True(submission.Queued, submission.Refusal);
        Assert.Equal("acceptance", Assert.Single(harness.Experiments.Added).Name);
    }

    [Fact]
    public async Task A_calibration_name_too_long_once_suffixed_is_refused_naming_what_was_typed()
    {
        // 120 characters is a valid experiment name; with "-calibration" it is 132.
        var typed = new string('a', 120);
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitCalibrationAsync(
            Calibration(experiment: typed, hypothesis: null),
            TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains($"'{typed}'", submission.Refusal, StringComparison.Ordinal);
        Assert.DoesNotContain(typed + CalibrationSuffix, submission.Refusal, StringComparison.Ordinal);
        Assert.Contains(CalibrationSuffix, submission.Refusal, StringComparison.Ordinal);
        Assert.Contains("128", submission.Refusal, StringComparison.Ordinal);
        Assert.Empty(harness.Jobs.Added);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
    }

    // LOW-1: a fee left out must not silently be zero; a contract on the request type.

    [Theory]
    [InlineData(nameof(CalibrationRequest.BuyFee))]
    [InlineData(nameof(CalibrationRequest.SellFee))]
    [InlineData(nameof(CalibrationRequest.SellTax))]
    [InlineData(nameof(CalibrationRequest.Spread))]
    [InlineData(nameof(CalibrationRequest.Slippage))]
    public void A_calibration_fee_has_no_default_value(string fee)
    {
        var parameter = Assert.Single(
            typeof(CalibrationRequest).GetConstructors().SelectMany(constructor => constructor.GetParameters()),
            parameter => string.Equals(parameter.Name, fee, StringComparison.Ordinal));

        Assert.False(parameter.HasDefaultValue, $"{fee} has a default; a fee left out must be refused, not zero.");
    }

    // LOW-2: refusals the calibration kind already makes, now pinned.

    [Theory]
    [InlineData("")]
    [InlineData("   ")]
    public async Task A_calibration_with_no_cost_model_name_is_refused(string costModel)
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitCalibrationAsync(
            Calibration(experiment: "phase-7", hypothesis: null) with { CostModelVersion = costModel },
            TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Equal("The cost model must be named.", submission.Refusal);
        Assert.Empty(harness.Jobs.Added);
        Assert.Empty(harness.Experiments.Added);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
    }

    [Theory]
    [InlineData(0)]
    [InlineData(-1)]
    [InlineData(101)]
    public async Task A_calibration_with_quantiles_out_of_range_is_refused(int quantiles)
    {
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitCalibrationAsync(
            Calibration(experiment: "phase-7", hypothesis: null) with { Quantiles = quantiles },
            TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.StartsWith("Quantiles must be between 1 and 100", submission.Refusal, StringComparison.Ordinal);
        Assert.Empty(harness.Jobs.Added);
        Assert.Empty(harness.Experiments.Added);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
    }

    /// <summary>A valid calibration request with five distinct, non-zero fees.</summary>
    private static CalibrationRequest Calibration(string? experiment, string? hypothesis) =>
        new(
            "0a1b2c3d4e5f6a7b",
            Feature: "momentum_3_0",
            TransformVersion: "raw",
            Quantiles: 3,
            CostModelVersion: "v1",
            BuyFee: 0.0015m,
            SellFee: 0.0016m,
            SellTax: 0.001m,
            Spread: 0.0012m,
            Slippage: 0.0007m,
            Experiment: experiment,
            Hypothesis: hypothesis);

    /// <summary>The experiment the worker records the run under, by its own rule (handlers.py).</summary>
    private static string RecordedUnder(ResearchJobSubmission submission)
    {
        Assert.NotNull(submission.Job);
        using var payload = System.Text.Json.JsonDocument.Parse(submission.Job.Payload);
        var experiment = payload.RootElement.GetProperty("experiment").GetString()!;
        return experiment.EndsWith(CalibrationSuffix, StringComparison.Ordinal) ? experiment : experiment + CalibrationSuffix;
    }

    private static void AssertSameJson(string expected, string actual)
    {
        using var left = System.Text.Json.JsonDocument.Parse(expected);
        using var right = System.Text.Json.JsonDocument.Parse(actual);

        Assert.True(
            System.Text.Json.Nodes.JsonNode.DeepEquals(
                System.Text.Json.Nodes.JsonNode.Parse(expected),
                System.Text.Json.Nodes.JsonNode.Parse(actual)),
            $"expected {expected} but the backend wrote {actual}");
    }

    /// <summary>Reads the payload fixture the Python side is tested against.</summary>
    private static string JobFixture(string kind)
    {
        var directory = new DirectoryInfo(AppContext.BaseDirectory);

        while (directory is not null)
        {
            var candidate = Path.Combine(directory.FullName, "quant", "tests", "fixtures", "jobs", kind + ".json");

            if (File.Exists(candidate))
            {
                return File.ReadAllText(candidate);
            }

            directory = directory.Parent;
        }

        throw new FileNotFoundException($"quant/tests/fixtures/jobs/{kind}.json was not found above the test binary.");
    }

    private sealed class Harness
    {
        public Harness(IReadOnlyList<int> versions)
        {
            Service = new ResearchJobService(
                Jobs,
                Experiments,
                Runs,
                new VersionsOnlyStore(versions),
                UnitOfWork,
                new FakeClock(Now));
        }

        public FakeExperimentRepository Experiments { get; } = new();

        public FakeJobRepository Jobs { get; } = new();

        public FakeUnitOfWork UnitOfWork { get; } = new();

        public FakeRuns Runs { get; } = new();

        public ResearchJobService Service { get; }
    }

    private sealed class FakeJobRepository : IResearchJobRepository
    {
        public List<ResearchJob> Added { get; } = [];

        public void Add(ResearchJob job) => Added.Add(job);

        public Task<ResearchJob?> FindAsync(ResearchJobId id, CancellationToken cancellationToken = default) =>
            Task.FromResult(Added.FirstOrDefault(job => job.Id == id));

        public Task<IReadOnlyList<ResearchJob>> ListRecentAsync(
            int limit,
            CancellationToken cancellationToken = default) =>
            Task.FromResult<IReadOnlyList<ResearchJob>>(Added);
    }

    private sealed class FakeExperimentRepository : IExperimentRepository
    {
        private readonly List<Experiment> _held = [];

        public List<Experiment> Added { get; } = [];

        public void Hold(Experiment experiment) => _held.Add(experiment);

        public Task<Experiment?> FindByNameAsync(string name, CancellationToken cancellationToken = default) =>
            Task.FromResult(_held.Concat(Added).FirstOrDefault(experiment => experiment.Name == name));

        public void Add(Experiment experiment) => Added.Add(experiment);
    }

    private sealed class FakeRuns : IResearchRunRepository
    {
        public List<ResearchRunView> Held { get; } = [];

        public Task<ResearchRunView?> FindAsync(Guid id, CancellationToken cancellationToken = default) =>
            Task.FromResult<ResearchRunView?>(null);

        public Task<IReadOnlyList<ResearchRunView>> ListRecentAsync(
            string? experimentName,
            int limit,
            CancellationToken cancellationToken = default) =>
            Task.FromResult<IReadOnlyList<ResearchRunView>>(
                [.. Held.Where(view => experimentName is null || view.ExperimentName == experimentName).Take(limit)]);
    }

    /// <summary>A store that knows which builds exist and nothing else.</summary>
    private sealed class VersionsOnlyStore(IReadOnlyList<int> versions) : IDatasetStore
    {
        public Task<IReadOnlyList<int>> ListVersionsAsync(
            string datasetId,
            CancellationToken cancellationToken = default) =>
            Task.FromResult(versions);

        public Task<DatasetFile> WriteBarsAsync(
            string datasetId,
            int version,
            IReadOnlyList<DatasetBar> bars,
            CancellationToken cancellationToken = default) =>
            throw new NotSupportedException();

        public Task<DatasetFile> WriteFundamentalsAsync(
            string datasetId,
            int version,
            IReadOnlyList<DatasetFundamentalsRow> rows,
            CancellationToken cancellationToken = default) =>
            throw new NotSupportedException();

        public Task WriteManifestAsync(
            DatasetManifest manifest,
            CancellationToken cancellationToken = default) =>
            throw new NotSupportedException();

        public Task<DatasetManifest?> ReadManifestAsync(
            string datasetId,
            int version,
            CancellationToken cancellationToken = default) =>
            throw new NotSupportedException();

        public Task<string?> ComputeHashAsync(
            string datasetId,
            int version,
            string fileName,
            CancellationToken cancellationToken = default) =>
            throw new NotSupportedException();
    }
}
