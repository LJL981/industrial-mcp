TYPE KvBatchResult : STRUCT
    SumValue : DINT;
    TotalCount : DINT;
END_STRUCT
END_TYPE

VAR_GLOBAL
    KvBatchSamples : ARRAY[0..3] OF DINT;
    KvBatchSummary : KvBatchResult;
END_VAR

FUNCTION_BLOCK KvAccumulate
VAR_INPUT
    AddValue : DINT;
    LastValue : DINT;
END_VAR
VAR_OUTPUT
    OutValue : DINT;
END_VAR
OutValue := LastValue + AddValue;
END_FUNCTION_BLOCK

PROGRAM KvBatchMain
VAR
    SampleIndex : INT;
    LocalSum : DINT;
    Accumulator : KvAccumulate;
    NextValue : DINT;
END_VAR
LocalSum := 0;
FOR SampleIndex := 0 TO 3 DO
    Accumulator(AddValue := KvBatchSamples[SampleIndex], LastValue := LocalSum, OutValue => NextValue);
    LocalSum := NextValue;
END_FOR;
KvBatchSummary.SumValue := LocalSum;
KvBatchSummary.TotalCount := 4;
END_PROGRAM
